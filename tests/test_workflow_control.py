"""G02 / V07–09: synthetic effects only; no provider calls or real credentials."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import multiprocessing
import threading

import pytest

from tollgate.workflow_control import AttemptIdentity, ControlError, Quote, WorkflowControl, WorkflowScope

SCOPE = WorkflowScope("project-a", "workflow-a")
QUOTE = Quote("dummy-v1", "dummy", "bounded-send", "local-dummy", 60, "fixed-v1")


@pytest.fixture(autouse=True)
def isolated_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    from tollgate.app_config import load_config
    load_config(force=True, root=tmp_path)


def identity(n="a", **changes):
    return replace(AttemptIdentity(SCOPE, "task:1", "codex", "codex-lane", n, "a" * 64), **changes)


def control(root, **changes):
    return WorkflowControl(root=root, admission=lambda *_: True,
                           registered_quotes={QUOTE.adapter_id: QUOTE}, **changes)


def setup(root, amount=100):
    c = control(root)
    c.configure_budget(SCOPE, "codex", "codex-lane", amount)
    return c


def test_concurrent_reservations_and_independent_ai_lanes(tmp_path):
    c = setup(tmp_path)
    c.configure_budget(SCOPE, "grok", "grok-lane", 100)
    with ThreadPoolExecutor(2) as pool:
        states = list(pool.map(lambda n: control(tmp_path).reserve(identity(n), QUOTE)["state"], ["a", "b"]))
    assert sorted(states) == ["DENIED", "RESERVED"]
    assert c.status(SCOPE)["budgets"][0]["reserved"] == 60
    assert c.reserve(identity("c", actor_id="grok", consumer_id="grok-lane"), QUOTE)["state"] == "RESERVED"
    with pytest.raises(ControlError, match="BUDGET_LANE_CONFLICT"):
        c.reserve(identity("d", consumer_id="alternate-key"), QUOTE)
    with pytest.raises(ControlError, match="BUDGET_LANE_CONFLICT"):
        c.configure_budget(SCOPE, "codex", "alternate-key", 100)
    with pytest.raises(ControlError, match="NOT_AUTHORIZED"):
        c.configure_budget(SCOPE, "codex", "codex-lane", 101)


def _reserve_process(root, name, output):
    output.put(control(root).reserve(identity(name), QUOTE)["state"])


def test_cross_process_atomicity(tmp_path):
    setup(tmp_path)
    context = multiprocessing.get_context("spawn")
    output = context.Queue()
    processes = [context.Process(target=_reserve_process, args=(tmp_path, name, output)) for name in ("a", "b")]
    for process in processes:
        process.start()
    for process in processes:
        process.join(10)
        assert process.exitcode == 0
    assert sorted([output.get(timeout=2), output.get(timeout=2)]) == ["DENIED", "RESERVED"]


def test_stop_before_dispatch_and_persistent_barrier(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    stopped = c.stop(SCOPE, "stop-1")
    assert stopped["status"] == "EFFECTIVE" and stopped["further_dispatch_blocked"]
    calls = []
    assert control(tmp_path).dispatch(identity(), lambda: calls.append(1))["state"] == "CANCELLED_NO_SEND"
    assert not calls
    assert control(tmp_path).reserve(identity("b"), QUOTE)["reason_code"] == "WORKFLOW_STOPPED"
    assert control(tmp_path).status(SCOPE)["budgets"][0]["reserved"] == 0
    assert not control(tmp_path).stop(SCOPE, "stop-2")["abort_confirmed"]


def test_stop_during_send_is_pending_not_false_termination(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    entered, release = threading.Event(), threading.Event()
    def send():
        entered.set()
        assert release.wait(3)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(c.dispatch, identity(), send)
        assert entered.wait(2)
        assert control(tmp_path, lock_timeout_s=.04).stop(SCOPE, "stop-1")["status"] == "PENDING"
        # Other workflow can be stopped without waiting for the active network path.
        assert control(tmp_path).stop(WorkflowScope("project-a", "other"), "stop-other")["status"] == "EFFECTIVE"
        release.set()
        assert future.result(2)["state"] == "OUTCOME_UNKNOWN"
    stopped = c.stop(SCOPE, "stop-1")
    assert stopped["status"] == "EFFECTIVE" and stopped["external_effect"] == "unknown"
    assert not stopped["abort_confirmed"]


def test_unknown_timeout_restart_day_rollover_never_replays_or_releases(tmp_path, monkeypatch):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    calls = []
    def send():
        calls.append(1)
        raise TimeoutError("synthetic-secret-must-not-appear")
    assert c.dispatch(identity(), send)["state"] == "OUTCOME_UNKNOWN"
    monkeypatch.setattr("tollgate.usage_ledger._today", lambda: "2099-01-01")
    restarted = control(tmp_path)
    restarted.reserve(identity(), QUOTE)
    restarted.dispatch(identity(), send)
    assert calls == [1]
    assert restarted.status(SCOPE)["budgets"][0]["reserved"] == 60
    assert "synthetic-secret" not in (tmp_path / "User" / "audit.jsonl").read_text()
    assert "a" * 64 not in (tmp_path / "User" / "audit.jsonl").read_text()


def test_crash_marker_is_unknown_and_never_replayed(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    # Simulate power loss after persistent marker and before transport response.
    with c._transaction(SCOPE) as (path, data):
        data["attempts"]["a"]["state"] = "DISPATCH_ATTEMPTED"
        c._commit(path, data)
    calls = []
    assert control(tmp_path).dispatch(identity(), lambda: calls.append(1))["state"] == "OUTCOME_UNKNOWN"
    assert not calls
    assert control(tmp_path).status(SCOPE)["budgets"][0]["reserved"] == 60


def test_same_id_changed_hash_or_foreign_scope_cannot_access_attempt(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        c.reserve(identity(request_hash="b" * 64), QUOTE)
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        c.get_attempt(identity(actor_id="someone-else"))
    with pytest.raises(ControlError, match="ATTEMPT_NOT_FOUND"):
        c.get_attempt(identity(scope=WorkflowScope("foreign-project", "workflow-a")))
    assert "request_hash" not in json.dumps(c.status(SCOPE))


def test_final_cost_evidence_idempotent_and_over_quote_incident(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    with pytest.raises(ControlError, match="SETTLEMENT_NOT_ALLOWED"):
        c.settle(identity(), 40, "bill-1", "receipt-1")
    c.dispatch(identity(), lambda: "NOT_A_BILL")
    c.settle(identity(), 40, "bill-1", "receipt-1")
    c.settle(identity(), 40, "bill-1", "receipt-1")
    assert c.status(SCOPE)["budgets"][0]["spent"] == 40
    with pytest.raises(ControlError, match="SETTLEMENT_CONFLICT"):
        c.settle(identity(), 41, "bill-1", "receipt-1")
    c.reserve(identity("b"), QUOTE)
    c.dispatch(identity("b"), lambda: None)
    assert c.settle(identity("b"), 65, "bill-2", "receipt-2")["reason_code"] == "ACCOUNTING_MISMATCH"
    assert c.status(SCOPE)["budgets"][0]["spent"] == 105
    assert c.reserve(identity("c"), QUOTE)["reason_code"] == "ACCOUNTING_MISMATCH"


@pytest.mark.parametrize("amount", [True, 1.5, -1, 10**16, "10"])
def test_money_strict_integer_and_bounded(tmp_path, amount):
    with pytest.raises(ControlError, match="INVALID_AMOUNT"):
        setup(tmp_path, amount)


def test_quote_only_from_trusted_registered_adapter_and_denial_tombstone(tmp_path):
    c = setup(tmp_path)
    fake = replace(QUOTE, max_cost_microusd=1)
    assert c.reserve(identity(), fake)["reason_code"] == "UNBOUNDED_COST"
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        c.reserve(identity(), QUOTE)
    assert c.reserve(identity(), fake)["state"] == "DENIED"


def test_corrupt_journal_fails_closed_and_rechecks_admission(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    closed = WorkflowControl(root=tmp_path, admission=lambda *_: False, registered_quotes={QUOTE.adapter_id: QUOTE})
    calls = []
    assert closed.dispatch(identity(), lambda: calls.append(1))["state"] == "CANCELLED_NO_SEND"
    assert not calls
    c._path(SCOPE).write_text("{bad-json")
    with pytest.raises(ControlError, match="JOURNAL_UNAVAILABLE"):
        c.status(SCOPE)


def test_lowered_limit_or_accounting_incident_blocks_prior_reservation(tmp_path):
    c = setup(tmp_path, 200)
    c.reserve(identity(), QUOTE)
    c.reserve(identity("b"), QUOTE)
    c.configure_budget(SCOPE, "codex", "codex-lane", 100)
    calls = []
    assert c.dispatch(identity(), lambda: calls.append(1))["reason_code"] == "BUDGET_EXCEEDED"
    # Lowering does not silently erase commitments; the other reservation remains.
    assert c.status(SCOPE)["budgets"][0]["reserved"] == 60
    c.configure_budget(SCOPE, "codex", "codex-lane", 200, authorize_increase=True)
    c.reserve(identity("c"), QUOTE)
    c.dispatch(identity("b"), lambda: None)
    c.settle(identity("b"), 61, "bill-over", "final-over")
    assert c.dispatch(identity("c"), lambda: calls.append(1))["reason_code"] == "ACCOUNTING_MISMATCH"
    assert not calls


def test_duplicate_json_keys_fail_closed(tmp_path):
    c = setup(tmp_path)
    text = c._path(SCOPE).read_text()
    c._path(SCOPE).write_text(text.replace('"seq":1', '"seq":0,"seq":1'))
    with pytest.raises(ControlError, match="JOURNAL_UNAVAILABLE"):
        c.status(SCOPE)


def test_existing_real_admission_freeze_blocks_workflow_dispatch(tmp_path, monkeypatch):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    monkeypatch.setattr("tollgate.freeze.is_frozen", lambda: True)
    monkeypatch.setattr("tollgate.freeze.freeze_status", lambda: {"reason": "synthetic freeze"})
    actual_admission = WorkflowControl(root=tmp_path, registered_quotes={QUOTE.adapter_id: QUOTE})
    calls = []
    assert actual_admission.dispatch(identity(), lambda: calls.append(1))["reason_code"] == "ADMISSION_DENIED"
    assert not calls


def test_same_billing_id_cannot_settle_two_attempts_and_dependency_is_redacted(tmp_path):
    c = setup(tmp_path, 200)
    c.reserve(identity(), QUOTE)
    c.dispatch(identity(), lambda: None)
    c.settle(identity(), 40, "one-bill", "receipt")
    c.reserve(identity("b"), QUOTE)
    c.dispatch(identity("b"), lambda: None)
    with pytest.raises(ControlError, match="SETTLEMENT_CONFLICT"):
        c.settle(identity("b"), 40, "one-bill", "receipt")
    assert c.status(SCOPE)["budgets"][0]["reserved"] == 60
    assert c.reserve(identity("blocked"), QUOTE)["reason_code"] == "PROJECT_OUTCOME_UNKNOWN"
    c.settle(identity("b"), 40, "second-bill", "second-receipt")
    c.reserve(identity("held"), QUOTE)
    def broken(*_):
        raise RuntimeError("must-not-leak-secret")
    broken_control = WorkflowControl(root=tmp_path, admission=broken, registered_quotes={QUOTE.adapter_id: QUOTE})
    with pytest.raises(ControlError, match="DEPENDENCY_UNAVAILABLE") as error:
        broken_control.reserve(identity("c"), QUOTE)
    assert "must-not-leak-secret" not in str(error.value)
    assert c.status(SCOPE)["budgets"][0]["reserved"] == 60


def test_actual_daily_call_reservation_is_not_bypassed(tmp_path, monkeypatch):
    from tollgate.app_config import load_config, save_config
    cfg = load_config(force=True, root=tmp_path)
    cfg.setdefault("providers", {})["dummy"] = {"enabled": True, "max_calls_day": 1}
    save_config(cfg, root=tmp_path)
    c = setup(tmp_path, 200)
    c.reserve(identity(), QUOTE)
    c.reserve(identity("b"), QUOTE)
    calls = []
    assert c.dispatch(identity(), lambda: calls.append(1))["day_call_reserved"] is True
    c.settle(identity(), 40, "first", "confirmed")
    assert c.dispatch(identity("b"), lambda: calls.append(2))["reason_code"] == "DAY_LIMIT_DENIED"
    assert calls == [1]


@pytest.mark.parametrize("consumer", ["wrong:lane", "a" * 65])
def test_consumer_identity_never_collapses_into_anonymous_lane(tmp_path, consumer):
    with pytest.raises(ControlError, match="INVALID_CONSUMER"):
        identity(consumer_id=consumer)
    with pytest.raises(ControlError, match="INVALID_CONSUMER"):
        control(tmp_path).configure_budget(SCOPE, "codex", consumer, 100)


def test_final_zero_bill_is_still_evidenced_final_cost(tmp_path):
    c = setup(tmp_path)
    c.reserve(identity(), QUOTE)
    c.dispatch(identity(), lambda: None)
    c.settle(identity(), 0, "zero-bill", "final-zero-evidence")
    assert c.status(SCOPE)["budgets"][0]["cost_kind"] == "evidenced_final"


def test_named_openrouter_quotes_bind_account_without_resetting_actor_budget(tmp_path):
    import hashlib
    from contextlib import closing

    from tollgate.accounting import accounts, db

    refs = {"A": "env:OPENROUTER_API_KEY_A", "B": "env:OPENROUTER_API_KEY_B"}
    with closing(db.connect(root=tmp_path)) as connection:
        for name, reference in refs.items():
            accounts.add_account(connection, name, "openrouter", "api", credential_ref=reference)

    def quote(account, reference):
        return Quote(
            "route-" + account, "openrouter", "chat", account, 60, "synthetic",
            credential_ref_sha256=hashlib.sha256(reference.encode()).hexdigest(),
        )

    a, b = (quote(name, refs[name]) for name in ("A", "B"))
    mismatched = quote("B", refs["A"])

    def controller(*quotes):
        return WorkflowControl(
            root=tmp_path, admission=lambda *_: True,
            registered_quotes={item.adapter_id: item for item in quotes},
        )

    control = controller(a, b)
    control.configure_budget(SCOPE, "codex", "codex-lane", 100)
    assert controller(mismatched).reserve(identity("wrong"), mismatched)["state"] == "DENIED"

    with ThreadPoolExecutor(2) as pool:
        reservations = list(pool.map(
            lambda pair: controller(a, b).reserve(identity(pair[0]), pair[1]),
            [("a", a), ("b", b)],
        ))
    accepted = {name for name, result in zip(("a", "b"), reservations) if result["state"] == "RESERVED"}
    assert len(accepted) == 1
    winner, = accepted
    assert {item["reason_code"] for item in reservations} == {"OK", "BUDGET_EXCEEDED"}
    calls = []
    assert control.dispatch(identity(winner), lambda: calls.append(winner))["state"] == "OUTCOME_UNKNOWN"
    assert calls == [winner]
    control.settle(identity(winner), 30, "settlement-1", "synthetic-usage")
    assert control.status(SCOPE)["budgets"][0]["spent"] == 30
    assert control.status(SCOPE)["budgets"][0]["reserved"] == 0

    other = b if winner == "a" else a
    assert control.reserve(identity("revoked"), other)["state"] == "RESERVED"
    with closing(db.connect(root=tmp_path)) as connection:
        accounts.update_account(connection, other.target_id, enabled=0)
    assert control.dispatch(identity("revoked"), lambda: calls.append("revoked"))["state"] == "CANCELLED_NO_SEND"
    assert calls == [winner]
    assert control.status(SCOPE)["budgets"][0]["spent"] == 30
    assert control.status(SCOPE)["budgets"][0]["reserved"] == 0


def test_explicit_continuation_reserves_one_successor_for_a_proven_unsent_call(tmp_path):
    c = setup(tmp_path, amount=40)
    original = identity()
    assert c.reserve(original, QUOTE)["reason_code"] == "BUDGET_EXCEEDED"
    c.configure_budget(SCOPE, "codex", "codex-lane", 150, authorize_increase=True)

    for changed in (
        replace(original, request_hash="b" * 64),
        replace(original, consumer_id="other-lane"),
    ):
        with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
            c.reserve_after_denial(changed, QUOTE)
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        c.reserve_after_denial(original, replace(QUOTE, target_id="other-account"))

    with ThreadPoolExecutor(2) as pool:
        first, second = list(pool.map(
            lambda _: control(tmp_path).reserve_after_denial(original, QUOTE),
            range(2),
        ))
    successor, receipt = first
    assert first == second and successor != original and receipt["state"] == "RESERVED"
    assert c.get_attempt(original)["state"] == "DENIED"

    sends = []
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: c.dispatch(successor, lambda: sends.append(1)), range(2)))
    assert sends == [1]
    with pytest.raises(ControlError, match="CONTINUATION_DENIED"):
        c.reserve_after_denial(successor, QUOTE)
    c.settle(successor, 31, "confirmed-cost", "provider-evidence")
    with pytest.raises(ControlError, match="CONTINUATION_DENIED"):
        c.reserve_after_denial(successor, QUOTE)
    budget, = c.status(SCOPE)["budgets"]
    assert (budget["spent"], budget["reserved"]) == (31, 0)


def test_vault_openrouter_dispatch_requires_unchanged_unique_binding(tmp_path):
    import hashlib
    from contextlib import closing
    from tollgate.accounting import accounts, db
    from tollgate.workflow_control import VAULT_CHAT

    ref = "4allpass:" + "a" * 64
    with closing(db.connect(root=tmp_path)) as conn:
        accounts.add_account(conn, "A", "openrouter", "api", credential_ref=ref)
        assert accounts.openrouter_credit_binding(conn, "A") is None
    quote = Quote(VAULT_CHAT, "openrouter", "chat", "A", 60, "synthetic",
                  hashlib.sha256(ref.encode()).hexdigest())
    with pytest.raises(ControlError):
        replace(quote, credential_ref_sha256=None)
    with pytest.raises(ControlError):
        replace(quote, operation="other")
    legacy = replace(quote, adapter_id="route-A")
    c = WorkflowControl(root=tmp_path, admission=lambda *_: True,
                        registered_quotes={VAULT_CHAT: quote, legacy.adapter_id: legacy})
    c.configure_budget(SCOPE, "codex", "codex-lane", 100)
    assert c.reserve(identity("legacy"), legacy)["state"] == "DENIED"
    assert c.reserve(identity("first"), quote)["state"] == "RESERVED"
    assert c.reserve(identity("second"), quote)["reason_code"] == "BUDGET_EXCEEDED"
    with closing(db.connect(root=tmp_path)) as conn:
        accounts.add_account(conn, "B", "openrouter", "api", credential_ref=ref)
    calls = []
    assert c.dispatch(identity("first"), lambda: calls.append(1))["state"] == "CANCELLED_NO_SEND"
    assert not calls
    assert c.status(SCOPE)["budgets"][0]["reserved"] == 0
    with closing(db.connect(root=tmp_path)) as conn:
        accounts.update_account(conn, "A", credential_ref="4allpass:" + "b" * 64)
    assert c.reserve(identity("changed"), quote)["state"] == "DENIED"

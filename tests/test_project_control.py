"""Two trusted routes, synthetic amounts and synchronous effects only."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from multiprocessing import get_context

import pytest

from tollgate.workflow_control import (
    AttemptIdentity,
    ControlError,
    Quote,
    WorkflowControl,
    WorkflowScope,
)

A = WorkflowScope("project", "first")
B = WorkflowScope("project", "second")
C = WorkflowScope("other", "first")
MAC = Quote("mac", "dummy", "send", "local", 60, "fixed")
DEBIAN = replace(MAC, adapter_id="debian")


def control(root):
    return WorkflowControl(
        root=root,
        admission=lambda *_: True,
        registered_quotes={"mac": MAC, "debian": DEBIAN},
    )


def order(scope, name):
    actor = "agent-b" if scope == B else "agent-a"
    return AttemptIdentity(scope, name, actor, actor, name, "a" * 64)


@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    from tollgate.app_config import load_config

    load_config(force=True, root=tmp_path)
    c = control(tmp_path)
    for scope in (A, B, C):
        actor = order(scope, "n").actor_id
        c.configure_budget(scope, actor, actor, 500)
    c.configure_project_budget(A.project_id, 200)
    return c


def _race(root, scope, quote, start, outputs):
    start.wait(10)
    outputs.put(control(root).reserve(order(scope, scope.workflow_id), quote)["state"])


def test_same_cap_across_processes(gate, tmp_path):
    gate.configure_project_budget("project", 100)
    ctx = get_context("spawn")
    start, results = ctx.Barrier(2), ctx.Queue()
    ps = [
        ctx.Process(target=_race, args=(tmp_path, s, q, start, results))
        for s, q in ((A, MAC), (B, DEBIAN))
    ]
    for p in ps:
        p.start()
    for p in ps:
        p.join(20)
        assert p.exitcode == 0
    assert sorted(results.get(timeout=2) for _ in ps) == ["DENIED", "RESERVED"]
    assert gate.project_status("project")["reserved"] == 60


@pytest.mark.parametrize("timeout", [True, False])
def test_unconfirmed_blocks_new_and_queued_across_restart(gate, tmp_path, timeout):
    a, b = order(A, "a"), order(B, "b")
    sent = []

    def provider():
        sent.append("one")
        if timeout:
            raise TimeoutError

    gate.reserve(a, MAC)
    gate.reserve(b, DEBIAN)
    gate.dispatch(a, provider)
    c = control(tmp_path)
    assert c.project_status("project")["unresolved"] == 1
    assert (
        c.reserve(order(B, "new"), DEBIAN)["reason_code"] == "PROJECT_OUTCOME_UNKNOWN"
    )
    assert c.dispatch(b, provider)["reason_code"] == "PROJECT_OUTCOME_UNKNOWN"
    assert c.project_status("project")["reserved"] == 60
    assert c.reserve(order(C, "a"), MAC)["state"] == "RESERVED"
    with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
        c.release(a)
    with pytest.raises(ControlError):
        c.settle(a, 0, "missing", "")
    assert c.project_status("project")["blocked"]
    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(
                lambda _: control(tmp_path).settle(a, 40, "bill", "proof"), range(2)
            )
        )
    with pytest.raises(ControlError, match="SETTLEMENT_CONFLICT"):
        c.settle(a, 41, "bill", "proof")
    assert c.project_status("project")["spent"] == 40
    assert c.project_status("project")["reserved"] == 0
    c.dispatch(a, provider)
    assert sent == ["one"]
    fresh = order(B, "fresh")
    assert c.reserve(fresh, DEBIAN)["state"] == "RESERVED"
    c.dispatch(fresh, provider)
    with pytest.raises(ControlError, match="SETTLEMENT_CONFLICT"):
        c.settle(fresh, 40, "bill", "proof")
    assert c.project_status("project")["blocked"]
    c.settle(fresh, 0, "no-charge", "final")
    assert not c.project_status("project")["blocked"]
    assert c.project_status("project")["spent"] == 40


def test_cross_workflow_duplicate_missing_journal_and_changed_limit(gate):
    a = order(A, "same")
    gate.reserve(a, MAC)
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        gate.reserve(order(B, "same"), DEBIAN)
    with pytest.raises(ControlError, match="PROJECT_BINDING_MISMATCH"):
        gate.reserve(
            order(B, "new"),
            DEBIAN,
            expected_project_journal_id="0" * 12 + "4" + "0" * 3 + "8" + "0" * 15,
        )
    gate.configure_project_budget("project", 50)
    assert (
        gate.dispatch(a, lambda: pytest.fail("unexpected"))["reason_code"]
        == "PROJECT_BUDGET_EXCEEDED"
    )
    gate._path(A).unlink()
    with pytest.raises(ControlError, match="PROJECT_JOURNAL_UNAVAILABLE"):
        gate.reserve(order(B, "another"), DEBIAN)


def test_racing_dispatches_serialize_before_provider(gate, tmp_path):
    sent = []
    a, b = order(A, "first"), order(B, "second")
    gate.reserve(a, MAC)
    gate.reserve(b, DEBIAN)
    with ThreadPoolExecutor(2) as pool:
        pair = list(
            pool.map(
                lambda x: control(tmp_path).dispatch(x, lambda: sent.append(x)), (a, b)
            )
        )
    assert len(sent) == 1
    assert sorted(x["reason_code"] for x in pair) == [
        "AWAITING_FINAL_EVIDENCE",
        "PROJECT_OUTCOME_UNKNOWN",
    ]


def test_no_implicit_second_budget_and_free_work_remains_available(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    c = control(tmp_path)
    for scope in (A, B):
        actor = order(scope, "n").actor_id
        c.configure_budget(scope, actor, actor, 100)
    assert c.reserve(order(A, "old"), MAC)["reason_code"] == "PROJECT_LIMIT_REQUIRED"
    pin = c.configure_project_budget("project", 100)
    with pytest.raises(ControlError, match="NOT_AUTHORIZED"):
        c.configure_project_budget("project", 101)
    c.reserve(order(A, "sent"), MAC, expected_project_journal_id=pin)
    c.dispatch(order(A, "sent"), lambda: None)
    free = replace(DEBIAN, max_cost_microusd=0, adapter_id="free")
    c.registered_quotes["free"] = free
    assert c.reserve(order(B, "free"), free)["state"] == "RESERVED"
    calls = []
    c.dispatch(order(B, "free"), lambda: calls.append(1))
    assert calls == [1] and c.project_status("project")["unresolved"] == 1


def test_registration_includes_uncertain_legacy_and_lost_index_is_not_reset(gate):
    import json

    a = order(A, "old")
    gate.reserve(a, MAC)
    gate.dispatch(a, lambda: None)
    index = gate._project_path("project")
    index.unlink()
    with pytest.raises(ControlError, match="PROJECT_JOURNAL_UNAVAILABLE"):
        gate.configure_project_budget("project", 100)
    # Construct legacy v1 fixtures in the isolated test tree.
    for scope in (A, B):
        path = gate._path(scope)
        row = json.loads(path.read_text())
        del row["project_journal_id"]
        path.write_text(json.dumps(row))
    gate.configure_project_budget("project", 100)
    assert (
        gate.reserve(order(B, "new"), DEBIAN)["reason_code"]
        == "PROJECT_OUTCOME_UNKNOWN"
    )
    gate.settle(a, 20, "legacy", "final")
    assert gate.project_status("project")["spent"] == 20

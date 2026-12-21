"""G03: cost, quota and budget under parallel agents: atomic reservation, settlement, release of unused reservations,
unknown consumption, outages, stop-only compatibility. Real tollgate.workflow_control + tariff data; no network."""
import multiprocessing
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from tollgate import accounting as ACC, providerdb as P
from tollgate.accounting import budget as BU, costing as CO, quotes as QU, usage as US
from tollgate.providerdb import importer as I
from tollgate.workflow_control import AttemptIdentity, ControlError, WorkflowControl, WorkflowScope

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"
SCOPE = WorkflowScope("proj-g03", "wf-1")


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path / "home"))
    from tollgate.app_config import load_config
    load_config(force=True, root=tmp_path / "home")


@pytest.fixture(scope="module")
def pdb():
    d = P.connect(":memory:", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d


def model_of(pdb):
    return pdb.execute("SELECT model_id FROM v_price WHERE provider_id='openrouter' AND component='input' AND unit='1M_tokens' AND variant='' AND status='official' AND CAST(amount AS REAL)>0 ORDER BY CAST(amount AS REAL) DESC LIMIT 1").fetchone()[0]


def ident(n, actor="agent-a", lane="lane-a", **kw):
    return replace(AttemptIdentity(SCOPE, "task:1", actor, lane, n, "a" * 64), **kw)


def mkctl(root, quote, **kw):
    return WorkflowControl(root=root, admission=lambda *_: True, registered_quotes={quote.adapter_id: quote}, **kw)


@pytest.fixture
def quote(pdb):
    q = QU.propose_quote(pdb, "or-chat", "openrouter", model_of(pdb), "chat", 100_000, 20_000)
    assert q and q.max_cost_microusd > 0 and "/" not in q.target_id
    return q


def status(ctl, actor="agent-a"):
    return next(b for b in ctl.status(SCOPE)["budgets"] if b["actor_id"] == actor)


# ------------------------------------------------------------------ quotes from tariff data
def test_quote_only_for_bounded_prices_everything_else_stays_unbounded(pdb, tmp_path):
    m = model_of(pdb)
    assert QU.propose_quote(pdb, "x", "openrouter", "no-such-model", "chat", 10, 10) is None
    cp = P.connect(":memory:", server=True); pdb.backup(cp)
    cp.execute("UPDATE price SET amount=NULL,status='unknown' WHERE provider_id='openrouter' AND model_id=? AND component='output'", (m,))
    assert QU.propose_quote(cp, "x", "openrouter", m, "chat", 10, 10) is None
    reg = QU.registry(pdb, [{"adapter_id": "ok", "provider": "openrouter", "model": m, "max_in": 1000, "max_out": 1000}, {"adapter_id": "no", "provider": "openrouter", "model": "ghost", "max_in": 1, "max_out": 1}])
    assert set(reg) == {"ok"}
    q = reg["ok"]
    ctl = WorkflowControl(root=tmp_path, admission=lambda *_: True, registered_quotes=reg)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", q.max_cost_microusd * 3)
    assert ctl.reserve(ident("a"), q)["state"] == "RESERVED"
    ghost = replace(q, adapter_id="no", target_id="ghost", max_cost_microusd=1)
    assert ctl.reserve(ident("b"), ghost)["reason_code"] == "UNBOUNDED_COST"                                         # no data -> no quote -> denied
    with pytest.raises(ValueError):
        QU.registry(pdb, [{"adapter_id": "d", "provider": "openrouter", "model": m, "max_in": 1, "max_out": 1}] * 2)


# ------------------------------------------------------------------ atomic reservation, parallel agents
def test_parallel_agents_cannot_overspend_threads(quote, tmp_path):
    k, n = 3, 16
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * k)
    res, over, stop = [], [], threading.Event()

    def watcher():
        while not stop.is_set():
            b = status(ctl)
            if b["spent"] + b["reserved"] > b["limit"]:
                over.append(b)
    w = threading.Thread(target=watcher); w.start()

    def work(i):
        res.append(mkctl(tmp_path, quote).reserve(ident(f"t{i}"), quote)["state"])
    ts = [threading.Thread(target=work, args=(i,)) for i in range(n)]
    [t.start() for t in ts]; [t.join() for t in ts]
    stop.set(); w.join()
    assert sorted(res) == ["DENIED"] * (n - k) + ["RESERVED"] * k and not over                                         # never above the limit, even transiently


def _reserve(root, q, name, out):
    out.put(mkctl(root, q).reserve(ident(name), q)["state"])


def test_parallel_agents_cannot_overspend_across_processes(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 2)
    ctx = multiprocessing.get_context("spawn")
    out = ctx.Queue()
    ps = [ctx.Process(target=_reserve, args=(tmp_path, quote, f"p{i}", out)) for i in range(5)]
    [p.start() for p in ps]; [p.join(60) for p in ps]
    states = sorted(out.get(timeout=10) for _ in ps)
    assert states == ["DENIED"] * 3 + ["RESERVED"] * 2


def test_independent_lanes_do_not_share_a_budget(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd)
    ctl.configure_budget(SCOPE, "agent-b", "lane-b", quote.max_cost_microusd)
    assert ctl.reserve(ident("a1"), quote)["state"] == "RESERVED" and ctl.reserve(ident("a2"), quote)["state"] == "DENIED"
    assert ctl.reserve(ident("b1", actor="agent-b", lane="lane-b"), quote)["state"] == "RESERVED"


# ------------------------------------------------------------------ settlement and release
def test_settlement_with_measured_usage_frees_the_unused_rest(pdb, quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 2)
    ctl.reserve(ident("s1"), quote); ctl.dispatch(ident("s1"), lambda: None)
    actual = CO.cost(pdb, "openrouter", model_of(pdb), CO.tokens(inp=40_000, out=5_000), "measured")["microusd"]
    assert 0 < actual < quote.max_cost_microusd
    ctl.settle(ident("s1"), actual, "set-1", "usage:evidence-1")
    b = status(ctl)
    assert b["spent"] == actual and b["reserved"] == 0 and b["available"] == quote.max_cost_microusd * 2 - actual
    assert ctl.reserve(ident("s2"), quote)["state"] == "RESERVED"                                                    # freed budget is usable
    with pytest.raises(ControlError, match="SETTLEMENT_CONFLICT"):
        ctl.settle(ident("s1"), actual + 1, "set-1", "usage:evidence-1")                                              # no silent re-booking


def test_unused_reservation_is_released_and_reusable_by_another_agent(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 2)
    for n in ("r1", "r2"):
        assert ctl.reserve(ident(n), quote)["state"] == "RESERVED"
    assert ctl.reserve(ident("r3"), quote)["state"] == "DENIED" and status(ctl)["available"] == 0
    r = ctl.release(ident("r1"))
    assert r["state"] == "CANCELLED_NO_SEND" and r["reason_code"] == "RELEASED" and r["reserved_microusd"] == 0
    assert status(ctl)["reserved"] == quote.max_cost_microusd
    assert ctl.release(ident("r1"))["reason_code"] == "RELEASED"                                                      # idempotent
    assert ctl.reserve(ident("r4"), quote)["state"] == "RESERVED"                                                    # the freed share is available again
    with pytest.raises(ControlError, match="ATTEMPT_NOT_FOUND"):
        ctl.release(ident("nope"))
    with pytest.raises(ControlError, match="IDEMPOTENCY_CONFLICT"):
        ctl.release(ident("r2", request_hash="b" * 64))                                                              # another request's reservation cannot be released


def test_release_is_refused_once_dispatch_started_or_settled(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 3)
    ctl.reserve(ident("d1"), quote); ctl.dispatch(ident("d1"), lambda: None)
    with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
        ctl.release(ident("d1"))
    ctl.settle(ident("d1"), 10, "set-d", "ev")
    with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
        ctl.release(ident("d1"))
    assert status(ctl)["spent"] == 10


@pytest.mark.parametrize("capacity", [10, 20])
def test_released_attempt_cannot_dispatch_and_concurrent_release_vs_dispatch_has_one_winner(quote, tmp_path, capacity):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * capacity)
    ctl.reserve(ident("x1"), quote); ctl.release(ident("x1"))
    sent = []
    assert ctl.dispatch(ident("x1"), lambda: sent.append(1))["state"] == "CANCELLED_NO_SEND" and not sent              # a released reservation never sends
    sent.clear()
    final = []
    for i in range(20):
        receipt = ctl.reserve(ident(f"c{i}"), quote)
        if receipt["state"] == "DENIED":
            # Ten confirmed charges can consume the entire smaller test budget.
            assert len(sent) == capacity and receipt["reason_code"] == "BUDGET_EXCEEDED"
            assert ctl.dispatch(ident(f"c{i}"), lambda: sent.append(i))["state"] == "DENIED"
            assert i not in sent
            with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
                ctl.release(ident(f"c{i}"))
            continue
        assert receipt["state"] == "RESERVED" and len(sent) < capacity
        r = {}

        def rel(i=i, r=r):
            try:
                ctl.release(ident(f"c{i}")); r["rel"] = "ok"
            except Exception as e:  # noqa: BLE001 - ControlError, or a lock timeout under contention (CI is slower)
                r["rel"] = getattr(e, "code", type(e).__name__)

        def dis(i=i, r=r):
            try:
                r["dis"] = mkctl(tmp_path, quote).dispatch(ident(f"c{i}"), lambda: sent.append(i))["state"]
            except Exception as e:  # noqa: BLE001
                r["dis"] = getattr(e, "code", type(e).__name__)
        ts = [threading.Thread(target=rel), threading.Thread(target=dis)]
        [t.start() for t in ts]; [t.join() for t in ts]
        for _ in range(3):                                                    # a lock timeout is a lost race, not a result: retry the loser until the attempt is decided
            st = ctl.get_attempt(ident(f"c{i}"))["state"]
            if st != "RESERVED":
                break
            ctl.release(ident(f"c{i}"))
        final.append((i, ctl.get_attempt(ident(f"c{i}"))["state"], r))
        if i in sent:
            ctl.settle(ident(f"c{i}"), quote.max_cost_microusd, f"bill-{i}", f"final-{i}")
    # the invariant, independent of timing: an attempt is EITHER released (and never sent) OR dispatched (and then not releasable) - never both
    for i, st, r in final:
        if st == "CANCELLED_NO_SEND":
            assert i not in sent, (i, r)
        else:
            assert st in ("OUTCOME_UNKNOWN", "DISPATCH_ATTEMPTED", "SETTLED") and i in sent, (i, st, r)
            with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
                ctl.release(ident(f"c{i}"))
    assert len(final) >= capacity
    dispatched = sum(1 for _, st, _ in final if st != "CANCELLED_NO_SEND")
    assert len(sent) == dispatched <= capacity
    assert status(ctl)["spent"] == quote.max_cost_microusd * dispatched
    assert status(ctl)["reserved"] == 0


# ------------------------------------------------------------------ unknown consumption, overrun, outage
def test_unknown_outcome_keeps_the_maximum_held_until_evidence_arrives(pdb, quote, tmp_path):
    adb = ACC.connect(tmp_path / "a.db")
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 2)
    ctl.reserve(ident("u1"), quote)
    def boom():
        raise ConnectionError("provider dropped the connection after sending")
    try:
        ctl.dispatch(ident("u1"), boom)
    except ConnectionError:
        pass
    assert ctl.get_attempt(ident("u1"))["state"] == "OUTCOME_UNKNOWN" and status(ctl)["reserved"] == quote.max_cost_microusd        # conservative: still held, no TTL
    US.record(adb, pdb, provider="openrouter", model=model_of(pdb), units={}, usage_quality="unknown", task="u1")                # accounting records it as unknown, never as 0
    assert adb.execute("SELECT cost_quality,cost_microusd FROM usage_event").fetchone()[:] == ("unknown", None)
    assert ctl.reserve(ident("u2"), quote)["reason_code"] == "PROJECT_OUTCOME_UNKNOWN"
    ctl.settle(ident("u1"), 1234, "set-u", "late-usage-report")                                                      # evidence arrives later: held amount becomes the real cost
    assert status(ctl)["spent"] == 1234 and status(ctl)["reserved"] == 0
    assert ctl.reserve(ident("u3"), quote)["state"] == "RESERVED"


def test_overrun_blocks_the_lane_and_other_lanes_continue(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 5)
    ctl.configure_budget(SCOPE, "agent-b", "lane-b", quote.max_cost_microusd * 5)
    ctl.reserve(ident("o1"), quote); ctl.dispatch(ident("o1"), lambda: None)
    ctl.settle(ident("o1"), quote.max_cost_microusd + 1, "set-o", "ev")
    assert ctl.reserve(ident("o2"), quote)["reason_code"] == "ACCOUNTING_MISMATCH"
    assert ctl.reserve(ident("b1", actor="agent-b", lane="lane-b"), quote)["state"] == "RESERVED"


def test_journal_and_budget_survive_a_restart_and_work_without_any_network(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 2)
    ctl.reserve(ident("k1"), quote)
    again = mkctl(tmp_path, quote)                                                                                   # "process restart": new instance, same journal
    assert status(again)["reserved"] == quote.max_cost_microusd and again.reserve(ident("k1"), quote)["state"] == "RESERVED"        # idempotent replay
    assert again.reserve(ident("k2"), quote)["state"] == "RESERVED" and again.reserve(ident("k3"), quote)["state"] == "DENIED"


def test_budget_policy_unknown_spend_and_hard_stop_coexist_with_reservations(pdb, tmp_path):
    adb = ACC.connect(tmp_path / "a.db")
    m = model_of(pdb)
    US.record(adb, pdb, provider="openrouter", model=m, units=CO.tokens(inp=1_000_000), usage_quality="measured")
    US.record(adb, pdb, provider="openrouter", model="mystery", units=CO.tokens(inp=1), usage_quality="measured")           # unknown cost
    US.record(adb, pdb, provider="openrouter", model=m, units=CO.tokens(inp=1_000_000), usage_quality="estimated")
    BU.set_policy(adb, "provider", 10**12, scope_id="openrouter", win="month", mode="hard")
    p = BU.evaluate(adb)[0]
    assert p["firm_microusd"] > 0 and p["estimated_microusd"] > 0 and p["unknown_events"] == 1 and p["state"] == "ok"        # three kinds of spend kept apart


# ------------------------------------------------------------------ stop-only contract untouched
def test_stop_only_mode_is_untouched_by_release_and_bounded_calls(quote, tmp_path):
    ident_p = AttemptIdentity(SCOPE, "task:p", "cli-agent", "cli-lane", "p1", "c" * 64)
    ctl = WorkflowControl(root=tmp_path, admission=lambda *_: True, registered_quotes={quote.adapter_id: quote}, registered_process_actors={"cli-agent": "cli-lane"})
    with ctl.process_start(ident_p) as receipt:
        assert receipt["start_allowed"] is True
    for call in (lambda: ctl.release(ident_p), lambda: ctl.reserve(replace(ident_p, attempt_id="p2"), quote)):
        with pytest.raises(ControlError, match="CONTROL_MODE_CONFLICT"):
            call()
    ctl.stop(SCOPE, "stop-1")
    assert ctl.get_attempt(ident_p)["state"] in {"OUTCOME_UNKNOWN", "DISPATCH_ATTEMPTED"}                              # stop semantics as before


def test_stop_cancels_open_reservations_and_blocks_release_side_effects(quote, tmp_path):
    ctl = mkctl(tmp_path, quote)
    ctl.configure_budget(SCOPE, "agent-a", "lane-a", quote.max_cost_microusd * 3)
    ctl.reserve(ident("z1"), quote); ctl.reserve(ident("z2"), quote)
    assert ctl.stop(SCOPE, "stop-2")["further_dispatch_blocked"] is True
    assert status(ctl)["reserved"] == 0 and ctl.get_attempt(ident("z1"))["reason_code"] == "WORKFLOW_STOPPED"
    with pytest.raises(ControlError, match="RELEASE_NOT_ALLOWED"):
        ctl.release(ident("z2"))                                                                                      # already cancelled by the stop: not re-labelled as released


def test_price_rise_after_the_last_sync_is_covered_by_a_quote_margin_not_by_an_incident(pdb, tmp_path):
    """Live finding: prices moved between daily runs. Without margin a rise makes the settlement exceed the quote (incident);
    with a margin covering the movement it settles cleanly."""
    m = model_of(pdb)
    plain = QU.propose_quote(pdb, "m0", "openrouter", m, "chat", 100_000, 20_000)
    padded = QU.propose_quote(pdb, "m1", "openrouter", m, "chat", 100_000, 20_000, margin=0.10)
    assert padded.max_cost_microusd == -(-plain.max_cost_microusd * 11 // 10) and padded.price_basis.endswith(":margin0.1")
    with pytest.raises(ValueError):
        QU.propose_quote(pdb, "m2", "openrouter", m, "chat", 1, 1, margin=-0.1)
    risen = int(plain.max_cost_microusd * 1.08)                                    # the provider raised the price 8 % after our last sync
    for q, expect_incident in ((plain, True), (padded, False)):
        ctl = WorkflowControl(root=tmp_path / q.adapter_id, admission=lambda *_: True, registered_quotes={q.adapter_id: q})
        ctl.configure_budget(SCOPE, "agent-a", "lane-a", q.max_cost_microusd * 5)
        ctl.reserve(ident("a"), q); ctl.dispatch(ident("a"), lambda: None); ctl.settle(ident("a"), risen, "set-a", "ev")
        assert (ctl.reserve(ident("b"), q)["reason_code"] == "ACCOUNTING_MISMATCH") is expect_incident

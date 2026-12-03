"""G04: a KirOS stand-in uses ONLY the HTTP contract tollgate.kiros.v1 for model choice, resource limits and result feedback.

The stand-in owns every decision (TollGate never chooses). NOT the real KirOS: that side does not call TollGate yet.
"""
import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate.providerdb import importer as I

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def api(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOLLGATE_HOME", str(home))
    from tollgate.app_config import load_config
    from tollgate.providerdb import client
    load_config(force=True, root=home)
    loc = client.open_local(); I.import_dataset(loc, I.load_files(DATA))
    loc.execute("UPDATE sync_state SET last_ok_at=?,epoch='e',rev=1", (datetime.datetime.now(datetime.timezone.utc).isoformat(),))
    rows = loc.execute("SELECT m.model_id, CAST(p.amount AS REAL) a FROM v_model m JOIN v_price p USING(provider_id,model_id) WHERE m.provider_id='openrouter' AND p.component='input' AND p.unit='1M_tokens' AND p.variant='' AND p.amount IS NOT NULL AND CAST(p.amount AS REAL)>0 AND m.capabilities LIKE '%\"tools\"%' ORDER BY a").fetchall()
    loc.close()
    from tollgate.server_v1 import app
    cl = TestClient(app)
    assert cl.post("/v1/accounting/accounts", json={"account_id": "or", "provider_id": "openrouter", "access_kind": "api", "credential_ref": "env:OR"}).status_code == 200
    return cl, [r["model_id"] for r in rows]


PROFILE = {"tokens_in": 200_000, "tokens_out": 30_000}


class StandInKirOS:
    """KirOS's decision logic (stand-in): pick the candidate with the lowest measured cost per success once it has >= 3 finished tasks;
    try an unmeasured one first; never pick a model whose availability is not 'ok'."""

    def __init__(self, cl, candidates):
        self.cl, self.cands, self.n, self.per = cl, candidates, 0, {}

    def choose(self):
        est = self.cl.post("/v1/kiros/estimate", json={"candidates": [{"provider": "openrouter", "model": m} for m in self.cands], "profile": PROFILE}).json()["candidates"]
        ok = [c for c in est if c["availability"]["status"] == "ok"]
        done = lambda c: c["experience"]["succeeded"] + c["experience"]["failed"]  # noqa: E731
        fresh = [c for c in ok if done(c) < 3]
        if fresh:
            return min(fresh, key=done)["model"], est                                                      # explore the least-tried first
        known = [c for c in ok if c["experience"]["cost_per_success_microusd"] is not None]
        return min(known, key=lambda c: c["experience"]["cost_per_success_microusd"])["model"], est

    def run(self, model, success_of):
        self.n += 1
        self.per[model] = self.per.get(model, 0) + 1
        ok = success_of(model, self.per[model])
        tin, tout = PROFILE["tokens_in"], PROFILE["tokens_out"]
        r = self.cl.post("/v1/kiros/outcome", json={"task_id": f"T{self.n}", "provider": "openrouter", "model": model, "success": ok, "evidence_ref": f"kiros:{self.n}",
                                                     "duration_ms": 1000, "tokens_in": tin, "tokens_out": tout, "account": "or"}).json()
        assert r["cost_quality"] == "derived" and r["duplicate"] is False
        return ok


def test_model_choice_improves_from_reported_results(api):
    cl, models = api
    cheap, mid, pricey = models[0], models[len(models) // 2], models[-1]
    truth = {cheap: lambda i: i % 3 == 0, mid: lambda i: i % 3 != 0, pricey: lambda i: True}            # real quality unknown to TollGate
    k = StandInKirOS(cl, [cheap, mid, pricey])
    first = []
    for _ in range(9):
        m, _est = k.choose()
        first.append(m)
        k.run(m, lambda model, i: truth[model](i))
    assert set(first[:3]) == {cheap, mid, pricey}                                                         # explored each once (no experience yet)
    m, est = k.choose()
    by = {c["model"]: c["experience"] for c in est}
    # TollGate's numbers are the real ones, computed from reported results only
    assert all(by[x]["tasks"] >= 3 for x in (cheap, mid, pricey)) and by[pricey]["success_rate"] == 1.0 and by[cheap]["success_rate"] < by[mid]["success_rate"] < 1.0
    best = min((by[x]["cost_per_success_microusd"], x) for x in by if by[x]["cost_per_success_microusd"] is not None)[1]
    assert m == best                                                                                       # KirOS now picks what the measured numbers say
    # the cheapest list price is NOT automatically the cheapest per success - that is the point of feeding results back
    for x in (cheap, mid, pricey):                                                                         # independent check of TollGate's number: spend on all tasks / successes
        per_task = cl.post("/v1/kiros/estimate", json={"candidates": [{"provider": "openrouter", "model": x}], "profile": PROFILE}).json()["candidates"][0]["planned_cost"]["microusd"]
        assert abs(by[x]["cost_per_success_microusd"] - per_task * by[x]["tasks"] // by[x]["succeeded"]) <= by[x]["tasks"]


def test_resource_limits_are_respected_through_signals_and_availability(api):
    cl, models = api
    m = models[len(models) // 2]
    k = StandInKirOS(cl, models[:3])
    # budget: owner sets a hard limit; after spending it the runtime signal says stop and the stand-in obeys
    assert cl.post("/v1/accounting/budget/policies", json={"scope": "provider", "scope_id": "openrouter", "limit_microusd": 1, "mode": "hard"}).status_code == 200
    k.run(m, lambda *_: True)
    rt = cl.post("/v1/kiros/runtime", json={"provider": "openrouter", "model": m, "account": "or"}).json()
    assert "owner_hard_stop" in rt["signals"] and rt["budget"]["allowed"] is False
    stand_in_continues = rt["budget"]["allowed"]                                                           # KirOS's own decision: obey the owner's hard stop
    assert stand_in_continues is False
    # without a hard limit the same overspend is only a warning and KirOS may continue
    assert cl.post("/v1/accounting/budget/policies", json={"scope": "provider", "scope_id": "openrouter", "limit_microusd": 1, "mode": "warn"}).status_code == 200
    rt2 = cl.post("/v1/kiros/runtime", json={"provider": "openrouter", "model": m, "account": "or"}).json()
    assert "budget_exceeded" in rt2["signals"] and rt2["budget"]["allowed"] is True and "owner_hard_stop" not in rt2["signals"]


def test_team_feasibility_flags_a_parallelism_problem_before_the_team_starts(api):
    cl, models = api
    big = [{"role": f"w{i}", "provider": "openrouter", "model": models[0], "tokens_in": 10_000, "tokens_out": 1_000} for i in range(30)]
    t = cl.post("/v1/kiros/team", json={"members": big, "budget_microusd": 10**9}).json()
    assert t["fits_budget"] is True                                                                       # money is fine ...
    conc = [i for i in t["issues"] if i["issue"] == "concurrency_limit_exceeded"]
    assert not conc or conc[0]["members"] == 30                                                           # ... parallelism is flagged only if the published data has a limit
    ghost = cl.post("/v1/kiros/team", json={"members": big[:2] + [{"role": "x", "provider": "openrouter", "model": "ghost"}], "budget_microusd": 10**9}).json()
    assert ghost["fits_budget"] is None and ghost["members_with_unknown_cost"] == 1


def test_outcome_feedback_is_idempotent_across_retries_and_visible_in_reports(api):
    cl, models = api
    body = {"task_id": "T-r", "provider": "openrouter", "model": models[0], "success": True, "evidence_ref": "kiros:retry", "tokens_in": 1000, "tokens_out": 100, "account": "or"}
    first = cl.post("/v1/kiros/outcome", json=body).json()
    for _ in range(3):                                                                                    # network retries after a lost response
        again = cl.post("/v1/kiros/outcome", json=body).json()
        assert again["duplicate"] is True and again["event_id"] == first["event_id"]
    assert cl.get("/v1/accounting/report/per-task").json()[0]["tasks"] == 1
    assert cl.get("/v1/accounting/report/history", params={"group": "day"}).json()[0]["events"] == 1

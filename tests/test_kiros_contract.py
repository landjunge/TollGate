"""K01–K08 (TollGate side): contract tollgate.kiros.v1 - information for KirOS, outcomes back. TollGate never decides."""
import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate import accounting as ACC, providerdb as P
from tollgate.accounting import accounts as AC, budget as BU, costing as CO, kiros as KI, usage as US
from tollgate.providerdb import importer as I

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture(scope="module")
def pdb():
    d = P.connect(":memory:", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d


@pytest.fixture
def adb(tmp_path):
    return ACC.connect(tmp_path / "a.db")


def pick(pdb, n=3, provider="openrouter"):
    return [r["model_id"] for r in pdb.execute("SELECT DISTINCT m.model_id FROM v_model m JOIN v_price p ON p.provider_id=m.provider_id AND p.model_id=m.model_id WHERE m.provider_id=? AND p.component='input' AND p.unit='1M_tokens' AND p.amount IS NOT NULL AND CAST(p.amount AS REAL)>0 ORDER BY 1 LIMIT ?", (provider, n))]


# ----------------------------------------------------------------------------- K02
def test_resources_show_accounts_credit_quota_models_with_certainty_and_never_a_key(adb, pdb, monkeypatch):
    monkeypatch.setenv("TG_K_KEY", "sk-secret-value-1234567890abcdef")
    AC.add_account(adb, "or", "openrouter", "api", credential_ref="env:TG_K_KEY", pdb=pdb)
    AC.add_account(adb, "off", "claude", "api", pdb=pdb); AC.update_account(adb, "off", enabled=0)
    US.add_balance(adb, "or", amount_microusd=5_000_000, quality="measured", as_of="2026-01-01T00:00:00+00:00")
    US.record(adb, pdb, provider="openrouter", model="no-such", units=CO.tokens(inp=1), usage_quality="measured", account="or", ts="2026-01-02T00:00:00+00:00")
    r = KI.resources(adb, pdb, {"stale_warning": False})
    assert r["contract"] == "tollgate.kiros.v1" and [a["account_id"] for a in r["accounts"]] == ["or"]            # disabled account not offered
    a = r["accounts"][0]
    assert a["credential"]["present"] is True and a["credit"]["known"] and a["credit"]["certain"] is False and a["models_total"] > 10
    assert "claude" in r["providers_without_account"] and "sk-secret-value-1234567890abcdef" not in str(r)


# ----------------------------------------------------------------------------- K03
def test_capabilities_match_only_published_claims_unknown_listed_apart(pdb):
    r = KI.capabilities(pdb, ["text", "vision", "reasoning"])
    assert r["matches"] and all({"text", "vision", "reasoning"} <= set(m["capabilities"]) for m in r["matches"])
    assert not any(m["capabilities"] is None for m in r["matches"])
    assert {m["model"] for m in r["matches"]}.isdisjoint({m["model"] for m in r["unknown_capabilities"]})
    only_tts = KI.capabilities(pdb, ["tts"])["matches"]
    assert only_tts and all("tts" in m["capabilities"] for m in only_tts)
    big = KI.capabilities(pdb, ["text"], min_context=500_000)["matches"]
    assert all(m["context_tokens"] >= 500_000 for m in big)
    cp = pdb.execute("SELECT model_id,provider_id FROM v_model WHERE capabilities IS NOT NULL LIMIT 1").fetchone()
    assert "published claims" in r["note"]


def test_unknown_capabilities_are_never_assumed_to_match():
    d = P.connect(":memory:", server=True)
    I.import_dataset(d, I.load_files(DATA))
    d.execute("UPDATE model SET capabilities=NULL WHERE provider_id='claude'")
    r = KI.capabilities(d, ["text"])
    assert not any(m["provider"] == "claude" for m in r["matches"]) and any(m["provider"] == "claude" for m in r["unknown_capabilities"])


# ----------------------------------------------------------------------------- K04
def test_estimate_gives_planned_cost_experience_and_availability_without_choosing(adb, pdb):
    a, b, c = pick(pdb, 3)
    AC.add_account(adb, "or", "openrouter", "api", pdb=pdb)
    for i in range(4):
        e = US.record(adb, pdb, provider="openrouter", model=a, units=CO.tokens(inp=1_000_000), usage_quality="measured", account="or", task=f"x{i}", duration_ms=1000 * (i + 1))
        US.set_outcome(adb, e, "success" if i < 3 else "failure")
    r = KI.estimate(adb, pdb, [{"provider": "openrouter", "model": m} for m in (a, b, c)] + [{"provider": "openrouter", "model": "ghost"}], {"tokens_in": 100_000, "tokens_out": 20_000})
    cs = r["candidates"]
    assert cs[0]["experience"]["tasks"] == 4 and cs[0]["experience"]["success_rate"] == 0.75 and "4 finished" in cs[0]["quality_basis"]
    assert cs[1]["experience"]["success_rate"] is None and cs[1]["quality_basis"].startswith("unknown")                   # no invented quality score
    assert cs[3]["planned_cost"]["microusd"] is None and cs[3]["planned_cost"]["quality"] == "unknown"
    assert cs[0]["planned_cost"]["quality"] == "estimated" and cs[0]["availability"]["status"] == "ok"
    order = r["by_planned_cost"]
    known = [cs[i]["planned_cost"]["microusd"] for i in order if cs[i]["planned_cost"]["microusd"] is not None]
    assert known == sorted(known) and order[-1] == 3                                                                    # unknown last, never hidden
    assert KI.estimate(adb, pdb, [{"provider": "claude", "model": a}], {})["candidates"][0]["availability"]["status"] == "no_account"


def test_exhausted_quota_is_reported_as_unavailable(adb, pdb):
    cp = P.connect(":memory:", server=True); pdb.backup(cp)
    cp.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,status,source_ids,rev_from,data) VALUES('openrouter','account','','requests','PT1H',2,'rolling','official','[]',1,'{}')")
    AC.add_account(adb, "or", "openrouter", "api", pdb=cp)
    m = pick(cp, 1)[0]
    for _ in range(2):
        US.record(adb, cp, provider="openrouter", model=m, units=CO.tokens(inp=1), usage_quality="measured", account="or")
    av = KI.estimate(adb, cp, [{"provider": "openrouter", "model": m}], {})["candidates"][0]["availability"]
    assert av["status"] == "quota_exhausted" and "requests PT1H" in av["exhausted"]


# ----------------------------------------------------------------------------- K05
def test_team_feasibility_sums_known_costs_flags_unknown_and_concurrency(adb, pdb):
    cp = P.connect(":memory:", server=True); pdb.backup(cp)
    cp.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,status,source_ids,rev_from,data) VALUES('openrouter','account','','concurrency',NULL,2,NULL,'official','[]',1,'{}')")
    AC.add_account(adb, "or", "openrouter", "api", pdb=cp)
    a, b = pick(cp, 2)
    t = [{"role": "lead", "provider": "openrouter", "model": a, "tokens_in": 100_000, "tokens_out": 10_000}, {"role": "dev", "provider": "openrouter", "model": b, "tokens_in": 100_000, "tokens_out": 10_000},
         {"role": "rev", "provider": "openrouter", "model": a, "tokens_in": 50_000, "tokens_out": 5_000}]
    r = KI.team_feasibility(adb, cp, t, budget_microusd=10**9)
    assert r["members_with_unknown_cost"] == 0 and r["fits_budget"] is True and any(i["issue"] == "concurrency_limit_exceeded" and i["members"] == 3 and i["limit"] == 2 for i in r["issues"])
    assert KI.team_feasibility(adb, cp, t, budget_microusd=1)["fits_budget"] is False
    g = KI.team_feasibility(adb, cp, t + [{"role": "x", "provider": "openrouter", "model": "ghost"}], budget_microusd=10**9)
    assert g["members_with_unknown_cost"] == 1 and g["fits_budget"] is None                                              # unknown cost: no yes/no claimed
    assert KI.team_feasibility(adb, cp, t[:1])["fits_budget"] is None                                                   # no budget given: no claim


# ----------------------------------------------------------------------------- K06
def test_runtime_signals_budget_quota_credit_staleness_and_cheaper_alternatives(adb, pdb):
    AC.add_account(adb, "or", "openrouter", "api", pdb=pdb)
    cands = pdb.execute("SELECT m.model_id, CAST(p.amount AS REAL) a FROM v_model m JOIN v_price p USING(provider_id,model_id) WHERE m.provider_id='openrouter' AND p.component='input' AND p.unit='1M_tokens' AND p.variant='' AND p.amount IS NOT NULL AND m.capabilities LIKE '%\"text\"%' ORDER BY a DESC").fetchall()
    expensive, cheap = cands[0]["model_id"], cands[-1]["model_id"]
    assert cands[0]["a"] > cands[-1]["a"]
    US.add_balance(adb, "or", amount_microusd=1_000_000, quality="measured", as_of="2026-01-01T00:00:00+00:00")
    US.record(adb, pdb, provider="openrouter", model=expensive, units=CO.tokens(inp=1), usage_quality="measured", account="or", ts="2026-01-02T00:00:00+00:00", reported_microusd=950_000)
    BU.set_policy(adb, "provider", 1_000_000, scope_id="openrouter", win="month", mode="warn")
    r = KI.runtime(adb, pdb, provider="openrouter", model=expensive, account="or", profile={"tokens_in": 100_000, "tokens_out": 10_000}, sync_status={"stale_warning": True})
    assert {"credit_low", "provider_data_stale"} <= set(r["signals"]) and r["budget"]["allowed"] is True               # warn mode: signal, no stop
    assert r["alternatives"] and all(a["same_published_capabilities"] for a in r["alternatives"])
    base = KI.estimate(adb, pdb, [{"provider": "openrouter", "model": expensive}], {"tokens_in": 100_000, "tokens_out": 10_000})["candidates"][0]["planned_cost"]["microusd"]
    assert all(a["planned_cost_microusd"] < base for a in r["alternatives"]) and cheap in [a["model"] for a in r["alternatives"]] or len(r["alternatives"]) == 5
    US.record(adb, pdb, provider="openrouter", model=expensive, units=CO.tokens(inp=1), usage_quality="measured", account="or", reported_microusd=2_000)      # spend in the CURRENT month
    BU.set_policy(adb, "provider", 1_000, scope_id="openrouter", win="month", mode="hard")
    assert "owner_hard_stop" in KI.runtime(adb, pdb, provider="openrouter", account="or")["signals"]


# ----------------------------------------------------------------------------- K07
def test_outcome_reporting_is_idempotent_and_feeds_the_cost_per_success_numbers(adb, pdb):
    m = pick(pdb, 1)[0]
    o = {"task_id": "T-1", "provider": "openrouter", "model": m, "success": True, "evidence_ref": "kiros:run-1", "duration_ms": 4200, "tokens_in": 500_000, "tokens_out": 50_000}
    r1 = KI.report_outcome(adb, pdb, o)
    assert r1["duplicate"] is False and r1["cost_quality"] == "derived" and r1["cost_microusd"] > 0
    r2 = KI.report_outcome(adb, pdb, o)
    assert r2["duplicate"] is True and r2["event_id"] == r1["event_id"] and adb.execute("SELECT COUNT(*) FROM usage_event").fetchone()[0] == 1
    with pytest.raises(US.UsageError, match="different outcome"):
        KI.report_outcome(adb, pdb, dict(o, success=False))
    with pytest.raises(US.UsageError, match="missing"):
        KI.report_outcome(adb, pdb, {"task_id": "x"})
    KI.report_outcome(adb, pdb, {"task_id": "T-2", "provider": "openrouter", "model": m, "success": False, "evidence_ref": "kiros:run-2", "duration_ms": 1000, "reported_microusd": 7777})
    KI.report_outcome(adb, pdb, {"task_id": "T-3", "provider": "openrouter", "model": m, "success": True, "evidence_ref": "kiros:run-3"})          # nothing measured: cost unknown
    e = KI.estimate(adb, pdb, [{"provider": "openrouter", "model": m}], {"tokens_in": 1000})["candidates"][0]["experience"]
    assert (e["tasks"], e["succeeded"], e["failed"]) == (3, 2, 1) and e["sample_size_known_cost"] == 2                  # T-3 has unknown cost: excluded from the average, not counted as 0
    assert adb.execute("SELECT cost_quality FROM usage_event WHERE evidence_ref='kiros:run-3'").fetchone()[0] == "unknown"


# ----------------------------------------------------------------------------- K01 / K08 HTTP contract end to end
@pytest.fixture
def api(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOLLGATE_HOME", str(home))
    from tollgate.app_config import load_config
    from tollgate.providerdb import client
    load_config(force=True, root=home)
    loc = client.open_local(); I.import_dataset(loc, I.load_files(DATA))
    loc.execute("UPDATE sync_state SET last_ok_at=?,epoch='e',rev=1", (datetime.datetime.now(datetime.timezone.utc).isoformat(),)); loc.close()
    from tollgate.server_v1 import app
    return TestClient(app)


def test_http_contract_round_trip_kiros_asks_decides_and_reports_back(api):
    assert api.post("/v1/accounting/accounts", json={"account_id": "or", "provider_id": "openrouter", "access_kind": "api", "credential_ref": "env:X"}).status_code == 200
    r = api.get("/v1/kiros/resources").json()
    assert r["contract"] == "tollgate.kiros.v1" and r["accounts"][0]["account_id"] == "or" and r["sync"]["synced"] is True
    caps = api.get("/v1/kiros/capabilities", params={"need": "text,tools", "provider": "openrouter"}).json()
    models = [m["model"] for m in caps["matches"]][:3]
    assert models
    est = api.post("/v1/kiros/estimate", json={"candidates": [{"provider": "openrouter", "model": m} for m in models], "profile": {"tokens_in": 50_000, "tokens_out": 5_000}}).json()
    chosen = models[est["by_planned_cost"][0]]                                                                           # KirOS decides (here: cheapest planned)
    team = api.post("/v1/kiros/team", json={"members": [{"role": "dev", "provider": "openrouter", "model": chosen, "tokens_in": 50_000, "tokens_out": 5_000}], "budget_microusd": 10**9}).json()
    assert team["fits_budget"] is True
    rt = api.post("/v1/kiros/runtime", json={"provider": "openrouter", "model": chosen, "account": "or", "profile": {"tokens_in": 50_000, "tokens_out": 5_000}}).json()
    assert "signals" in rt and rt["budget"]["allowed"] is True
    out = api.post("/v1/kiros/outcome", json={"task_id": "T-9", "provider": "openrouter", "model": chosen, "success": True, "evidence_ref": "kiros:abc", "duration_ms": 3000, "tokens_in": 40_000, "tokens_out": 4_000}).json()
    assert out["duplicate"] is False and out["cost_quality"] == "derived"
    assert api.post("/v1/kiros/outcome", json={"task_id": "T-9", "provider": "openrouter", "model": chosen, "success": True, "evidence_ref": "kiros:abc"}).json()["duplicate"] is True
    assert api.post("/v1/kiros/outcome", json={"task_id": "T-9", "provider": "openrouter", "model": chosen, "success": False, "evidence_ref": "kiros:abc"}).status_code == 422
    est2 = api.post("/v1/kiros/estimate", json={"candidates": [{"provider": "openrouter", "model": chosen}], "profile": {}}).json()["candidates"][0]["experience"]
    assert est2["succeeded"] == 1 and est2["success_rate"] == 1.0                                                       # the outcome improves the next comparison
    assert api.get("/v1/accounting/report/per-task").json()[0]["succeeded"] == 1

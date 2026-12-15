"""T03–T06: accounts, usage, cost for all billing types, budgets. Local only."""
import datetime
import json
import sqlite3
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from tollgate import accounting as ACC, providerdb as P
from tollgate.accounting import accounts as AC, budget as BU, costing as CO, usage as US
from tollgate.providerdb import importer as I

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture(scope="module")
def pdb():
    d = P.connect(":memory:", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d


@pytest.fixture
def adb(tmp_path):
    return ACC.connect(tmp_path / "accounting.db")


def price(pdb, comp, unit):
    r = pdb.execute("SELECT provider_id,model_id,amount FROM v_price WHERE component=? AND unit=? AND variant='' AND quality_tier='' AND status='official' AND currency='USD' AND CAST(amount AS REAL)>0 "
                    "GROUP BY provider_id,model_id,component HAVING COUNT(*)=1 LIMIT 1", (comp, unit)).fetchone()
    assert r, (comp, unit)
    return r["provider_id"], r["model_id"], Decimal(r["amount"])


def usd(x):
    return int((x * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ----------------------------------------------------------------------------- T03 accounts
def test_accounts_hold_references_never_key_values(adb, pdb, monkeypatch):
    monkeypatch.setenv("TG_TEST_API_KEY", "sk-test-1234567890abcdefghij")
    AC.add_account(adb, "or-main", "openrouter", "api", credential_ref="env:TG_TEST_API_KEY", pdb=pdb)
    AC.add_account(adb, "cc-max", "claude", "subscription", plan_id=pdb.execute("SELECT plan_id FROM v_plan WHERE provider_id='claude' LIMIT 1").fetchone()[0], credential_ref="4allpass:item-7", pdb=pdb)
    for bad in ("sk-live-abcdefghijklmnopqrstuvwxyz0123456789", "Bearer abc", "env:with space", "https://x?key=1"):
        with pytest.raises(AC.AccountError, match="reference"):
            AC.add_account(adb, "x", "openrouter", "api", credential_ref=bad, pdb=pdb)
    with pytest.raises(AC.AccountError, match="unknown provider"):
        AC.add_account(adb, "y", "nope", "api", pdb=pdb)
    with pytest.raises(AC.AccountError, match="plan"):
        AC.add_account(adb, "z", "claude", "subscription")
    with pytest.raises(AC.AccountError, match="unknown plan"):
        AC.add_account(adb, "w", "claude", "subscription", plan_id="nope", pdb=pdb)
    with pytest.raises(AC.AccountError):
        AC.add_account(adb, "or-main", "openrouter", "api", pdb=pdb)                    # duplicate
    lst = {a["account_id"]: a for a in AC.list_accounts(adb, pdb)}
    assert lst["or-main"]["credential"] == {"ref": "env:TG_TEST_API_KEY", "present": True} and lst["or-main"]["models"] >= 14
    assert lst["cc-max"]["credential"]["present"] is None and lst["cc-max"]["plan"]["status"]        # only 4AllPass can tell
    assert "sk-test-1234567890abcdefghij" not in "\n".join(adb.iterdump())                           # value never stored (control: it is in the env)


def test_account_with_history_is_disabled_not_deleted(adb, pdb):
    AC.add_account(adb, "a1", "openrouter", "api", pdb=pdb)
    AC.add_account(adb, "a2", "openrouter", "api", pdb=pdb)
    US.record(adb, pdb, provider="openrouter", model="x", units={}, usage_quality="unknown", account="a1")
    assert AC.remove_account(adb, "a1") == "disabled" and AC.remove_account(adb, "a2") == "deleted"
    assert adb.execute("SELECT enabled FROM account WHERE account_id='a1'").fetchone()[0] == 0


# ----------------------------------------------------------------------------- T05 costing: every billing type
@pytest.mark.parametrize("comp,unit,use_unit,qty,factor", [
    ("input", "1M_tokens", "token", 123_456, Decimal(1) / 1_000_000),
    ("output", "1M_tokens", "token", 7_890, Decimal(1) / 1_000_000),
    ("cache_read", "1M_tokens", "1k_tokens", 50, Decimal(1_000) / 1_000_000),
    ("tts", "1k_tokens", "token", 2_500, Decimal(1) / 1_000),
    ("stt", "minute", "second", 90, Decimal(1) / 60),
    ("video", "video_second", "second", 12, Decimal(1)),
    ("image", "image", "image", 3, Decimal(1)),
    ("websearch", "1k_searches", "search", 40, Decimal(1) / 1_000),
    ("tool", "request", "request", 7, Decimal(1)),
])
def test_cost_matches_independent_calculation_for_each_billing_unit(pdb, comp, unit, use_unit, qty, factor):
    prov, model, amount = price(pdb, comp, unit)
    c = CO.cost(pdb, prov, model, {comp: {"quantity": qty, "unit": use_unit}}, "measured")
    assert c["quality"] == "derived" and c["microusd"] == usd(amount * Decimal(qty) * factor), (prov, model, comp)


def test_unsupported_unknown_and_missing_prices_make_the_total_unknown_with_a_floor(pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    u = {"input": {"quantity": 1_000_000, "unit": "token"}, "tts": {"quantity": 1000, "unit": "character"}}      # character: ambiguous unit
    c = CO.cost(pdb, prov, model, u, "measured")
    assert c["microusd"] is None and c["quality"] == "unknown" and c["floor"] == usd(a_in) and {p["status"] for p in c["parts"]} == {"priced", "no_price"}
    ch = pdb.execute("SELECT provider_id,model_id FROM v_price WHERE component='tts' AND unit='character' LIMIT 1").fetchone()
    assert CO.cost(pdb, ch[0], ch[1], {"tts": {"quantity": 100, "unit": "character"}}, "measured")["parts"][0]["status"] == "unit_unsupported"
    assert CO.cost(pdb, prov, model, {"input": {"quantity": 1, "unit": "token"}}, "measured", variant="fast")["quality"] == "unknown"        # no silent variant fallback
    assert CO.cost(pdb, prov, model, {"input": {"quantity": 1, "unit": "second"}}, "measured")["parts"][0]["status"] == "unit_mismatch"
    assert CO.cost(pdb, prov, model, {}, "measured")["quality"] == "unknown"


def test_quality_of_usage_carries_into_cost_and_reported_cost_wins(pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    u = CO.tokens(inp=1_000_000)
    assert CO.cost(pdb, prov, model, u, "estimated")["quality"] == "estimated"
    assert CO.cost(pdb, prov, model, u, "observed")["quality"] == "derived"
    c = CO.cost(pdb, prov, model, u, "unknown")
    assert c["quality"] == "unknown" and c["microusd"] is None and c["floor"] == usd(a_in)
    r = CO.cost(pdb, prov, model, u, "measured", reported_microusd=4242)
    assert r["quality"] == "measured" and r["microusd"] == 4242


def test_unknown_price_in_the_data_gives_unknown_cost(pdb):
    cp = sqlite3.connect(":memory:"); cp.row_factory = sqlite3.Row; pdb.backup(cp)
    prov, model, _ = price(cp, "input", "1M_tokens")
    cp.execute("UPDATE price SET amount=NULL,status='unknown' WHERE provider_id=? AND model_id=? AND component='input'", (prov, model))
    c = CO.cost(cp, prov, model, CO.tokens(inp=10), "measured")
    assert c["quality"] == "unknown" and c["parts"][0]["status"] == "price_unknown"


# ----------------------------------------------------------------------------- T04 usage / credit / quota
def test_subscription_usage_costs_nothing_but_is_recorded(adb, pdb):
    plan = pdb.execute("SELECT plan_id FROM v_plan WHERE provider_id='claude' LIMIT 1").fetchone()[0]
    AC.add_account(adb, "cc", "claude", "subscription", plan_id=plan, pdb=pdb)
    prov, model, _ = price(pdb, "input", "1M_tokens")
    e = US.record(adb, pdb, provider="claude", model="m", units=CO.tokens(inp=5000), usage_quality="measured", account="cc")
    r = adb.execute("SELECT cost_microusd,cost_quality,price_basis FROM usage_event WHERE event_id=?", (e,)).fetchone()
    assert (r[0], r[1]) == (0, "derived") and r[2] == f"subscription:{plan}"


def test_usage_events_are_append_only_and_outcome_is_set_once(adb, pdb):
    e = US.record(adb, pdb, provider="openrouter", model="m", units=CO.tokens(inp=1), usage_quality="measured")
    for sql in ("DELETE FROM usage_event", "UPDATE usage_event SET cost_microusd=1", "UPDATE usage_event SET ts='x'"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            adb.execute(sql)
    US.set_outcome(adb, e, "success")
    with pytest.raises(US.UsageError):
        US.set_outcome(adb, e, "failure")
    with pytest.raises(sqlite3.DatabaseError):
        adb.execute("UPDATE usage_event SET outcome='failure'")
    with pytest.raises(sqlite3.IntegrityError):
        adb.execute("INSERT INTO usage_event(ts,provider_id,units,usage_quality,cost_microusd,cost_quality) VALUES('t','p','{}','measured',NULL,'derived')")   # NULL cost must be 'unknown'


def test_credit_remaining_subtracts_only_firm_spend_and_flags_uncertainty(adb, pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    AC.add_account(adb, "k", prov, "api", pdb=pdb)
    US.add_balance(adb, "k", amount_microusd=10_000_000, quality="measured", source="provider api", as_of="2026-01-01T00:00:00+00:00")
    US.record(adb, pdb, provider=prov, model=model, units=CO.tokens(inp=1_000_000), usage_quality="measured", account="k", ts="2026-01-02T00:00:00+00:00")
    r = US.credit_remaining(adb, "k")
    assert r["remaining_microusd"] == 10_000_000 - usd(a_in) and r["certain"] is True and r["events_since_unknown_cost"] == 0
    US.record(adb, pdb, provider=prov, model=model, units=CO.tokens(inp=1_000_000), usage_quality="estimated", account="k", ts="2026-01-03T00:00:00+00:00")
    US.record(adb, pdb, provider=prov, model="no-such-model", units=CO.tokens(inp=1), usage_quality="measured", account="k", ts="2026-01-04T00:00:00+00:00")
    r = US.credit_remaining(adb, "k")
    assert r["certain"] is False and r["events_since_unknown_cost"] == 1 and r["spent_since_estimated_microusd"] == usd(a_in)
    assert r["remaining_microusd"] == 10_000_000 - usd(a_in) and r["remaining_lower_microusd"] == 10_000_000 - 2 * usd(a_in)          # estimated NOT subtracted from the firm figure
    US.add_balance(adb, "k", amount_microusd=None, quality="unknown")
    assert US.credit_remaining(adb, "k")["known"] is False
    with pytest.raises(US.UsageError):
        US.add_balance(adb, "k", amount_microusd=5, quality="unknown")
    assert US.credit_remaining(adb, "nobody")["known"] is False


def test_quota_view_measures_used_in_the_window_and_leaves_unknown_windows_unknown(adb, pdb):
    cp = sqlite3.connect(":memory:"); cp.row_factory = sqlite3.Row; pdb.backup(cp)
    cp.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,status,source_ids,rev_from,data) VALUES('openrouter','account','','requests','PT1M',5,'rolling','official','[]',1,'{}')")
    cp.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,status,source_ids,rev_from,data) VALUES('openrouter','account','','tokens','P1D',1000,'rolling','official','[]',1,'{}')")
    cp.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,status,source_ids,rev_from,data) VALUES('openrouter','account','','tokens','P1M',99,'calendar month','official','[]',1,'{}')")
    n = datetime.datetime(2026, 6, 1, 12, 0, tzinfo=datetime.timezone.utc)
    for i in range(3):
        US.record(adb, cp, provider="openrouter", model="m", units=CO.tokens(inp=100, out=50), usage_quality="measured", ts=(n - datetime.timedelta(seconds=10 + i)).isoformat())
    US.record(adb, cp, provider="openrouter", model="m", units=CO.tokens(inp=1), usage_quality="estimated", ts=(n - datetime.timedelta(hours=3)).isoformat())
    q = {(x["metric"], x["window"]): x for x in US.quota_view(adb, cp, "openrouter", n) if x["limit"] in (5, 1000, 99)}
    assert q[("requests", "PT1M")]["used"] == 3 and q[("requests", "PT1M")]["remaining"] == 2 and q[("requests", "PT1M")]["certain"] is True
    assert q[("tokens", "P1D")]["used"] == 3 * 150 + 1 and q[("tokens", "P1D")]["certain"] is False                                 # one estimated event in the window
    assert q[("tokens", "P1M")]["used"] is None and q[("tokens", "P1M")]["remaining"] is None                                       # calendar window: not guessed


# ----------------------------------------------------------------------------- T06 budget
def _spend(adb, pdb, microusd_tokens, **kw):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    US.record(adb, pdb, provider=kw.pop("provider", prov), model=model, units=CO.tokens(inp=microusd_tokens), usage_quality=kw.pop("q", "measured"), **kw)
    return usd(a_in * Decimal(microusd_tokens) / 1_000_000)


def test_thresholds_warn_exceeded_and_hard_only_when_configured(adb, pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    one = usd(a_in)
    BU.set_policy(adb, "global", 10 * one, win="month", warn_ratio=0.8, mode="warn")
    for _ in range(7):
        _spend(adb, pdb, 1_000_000)
    assert BU.evaluate(adb)[0]["state"] == "ok"
    _spend(adb, pdb, 1_000_000)
    assert BU.evaluate(adb)[0]["state"] == "warn"
    _spend(adb, pdb, 2_000_000)
    r = BU.evaluate(adb)[0]
    assert r["state"] == "exceeded" and r["stop"] is False and BU.check(adb)["allowed"] is True       # warn mode never stops anything
    BU.set_policy(adb, "global", 10 * one, win="month", mode="hard")
    c = BU.check(adb)
    assert c["allowed"] is False and "limit reached" in c["reasons"][0] and c["warnings"]


def test_unknown_spend_is_reported_with_its_floor_never_as_zero(adb, pdb):
    BU.set_policy(adb, "provider", 1_000_000, scope_id="openrouter", win="day")
    US.record(adb, pdb, provider="openrouter", model="no-such-model", units=CO.tokens(inp=1), usage_quality="measured")
    US.record(adb, pdb, provider="openrouter", model="no-such-model", units={"input": {"quantity": 1, "unit": "token"}}, usage_quality="unknown")
    r = BU.evaluate(adb)[0]
    assert r["unknown_events"] == 2 and r["firm_microusd"] == 0 and r["state"] == "ok"
    assert r["used_at_least_microusd"] == 0                                                     # nothing known at least - but the 2 unknown events are visible


def test_scopes_are_isolated_and_periods_roll_over(adb, pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    one = usd(a_in)
    BU.set_policy(adb, "account", 2 * one, scope_id="acct-a", win="day", mode="hard")
    BU.set_policy(adb, "project", 2 * one, scope_id="proj-x", win="month")
    day1 = datetime.datetime(2026, 3, 10, 9, tzinfo=datetime.timezone.utc)
    for _ in range(3):
        _spend(adb, pdb, 1_000_000, account="acct-a", project="proj-x", ts=day1.isoformat())
    assert BU.check(adb, account="acct-a", n=day1)["allowed"] is False
    assert BU.check(adb, account="acct-b", n=day1)["allowed"] is True                            # other account not affected
    assert BU.check(adb, account="acct-a", n=day1 + datetime.timedelta(days=1))["allowed"] is True   # next day: new period
    assert [w["scope"] for w in BU.check(adb, project="proj-x", n=day1)["warnings"]] == ["project"]
    assert BU.check(adb, project="proj-x", n=day1 + datetime.timedelta(days=30))["policies"][0]["state"] == "ok"   # next month


def test_alerts_are_recorded_once_per_period_and_level(adb, pdb):
    prov, model, a_in = price(pdb, "input", "1M_tokens")
    BU.set_policy(adb, "global", usd(a_in), win="month")
    _spend(adb, pdb, 2_000_000)
    for _ in range(3):
        BU.evaluate(adb)
    assert adb.execute("SELECT COUNT(*) FROM budget_alert WHERE level='exceeded'").fetchone()[0] == 1


def test_policy_validation(adb):
    with pytest.raises(BU.BudgetError):
        BU.set_policy(adb, "provider", 1)
    with pytest.raises(BU.BudgetError):
        BU.set_policy(adb, "global", 1, scope_id="x")
    with pytest.raises(BU.BudgetError):
        BU.set_policy(adb, "global", 1, mode="block")
    with pytest.raises(BU.BudgetError):
        BU.set_policy(adb, "global", -5)


def test_accounting_db_is_private_and_separate_from_the_tariff_db(tmp_path):
    db = ACC.connect(tmp_path / "accounting.db")
    assert (tmp_path / "accounting.db").stat().st_mode & 0o077 == 0
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"account", "usage_event", "budget_policy"} <= tables and not tables & {"price", "model", "provider"}


# ----------------------------------------------------------------------------- HTTP routes (open desk mode + consumer auth)
@pytest.fixture
def api(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOLLGATE_HOME", str(home))
    from fastapi.testclient import TestClient

    from tollgate.app_config import load_config
    from tollgate.providerdb import client
    load_config(force=True, root=home)
    local = client.open_local()
    I.import_dataset(local, I.load_files(DATA)); local.close()
    from tollgate.server_v1 import app
    return TestClient(app)


def test_routes_end_to_end(api):
    prov, model, a_in = price(_tariff(), "input", "1M_tokens")
    assert api.post("/v1/accounting/accounts", json={"account_id": "main", "provider_id": prov, "access_kind": "api", "credential_ref": "env:SOME_KEY"}).json() == {"ok": True}
    assert api.post("/v1/accounting/accounts", json={"account_id": "bad", "provider_id": prov, "access_kind": "api", "credential_ref": "sk-abcdefghijklmnopqrstuvwxyz012345"}).status_code == 422
    assert [a["account_id"] for a in api.get("/v1/accounting/accounts").json()] == ["main"]
    r = api.post("/v1/accounting/usage", json={"provider": prov, "model": model, "units": CO.tokens(inp=1_000_000), "usage_quality": "measured", "account": "main"}).json()
    assert r["cost_microusd"] == usd(a_in) and r["cost_quality"] == "derived"
    r2 = api.post("/v1/accounting/usage", json={"provider": prov, "model": "nope", "units": CO.tokens(inp=1), "usage_quality": "measured"}).json()
    assert r2["cost_microusd"] is None and r2["cost_quality"] == "unknown"
    assert api.post("/v1/accounting/usage", json={"provider": prov, "units": {}, "usage_quality": "guess"}).status_code == 422
    pid = api.post("/v1/accounting/budget/policies", json={"scope": "global", "limit_microusd": usd(a_in) // 2 or 1, "mode": "hard"}).json()["policy_id"]
    c = api.get("/v1/accounting/budget/check", params={"provider": prov}).json()
    assert pid and c["allowed"] is False and api.get("/v1/accounting/budget").json()[0]["state"] == "exceeded"
    assert api.get("/v1/accounting/credit/main").json()["known"] is False
    assert isinstance(api.get(f"/v1/accounting/quota/{prov}").json(), list)


def _tariff():
    d = P.connect(":memory:", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d


# ----------------------------------------------------------------------------- T08 reports
from tollgate.accounting import reports as RE  # noqa: E402


def _ev(adb, pdb, task, outcome, q="measured", model="m1", provider=None, ts="2026-05-01T10:00:00+00:00", ms=1000, tok=1_000_000):
    prov, mdl, _ = price(pdb, "input", "1M_tokens")
    e = US.record(adb, pdb, provider=provider or prov, model=model if model != "m1" else mdl, units=CO.tokens(inp=tok), usage_quality=q, task=task, duration_ms=ms, ts=ts)
    if outcome:
        US.set_outcome(adb, e, outcome)
    return e


def test_cost_per_successful_task_includes_failed_attempts_and_ignores_unknown(adb, pdb):
    prov, mdl, a_in = price(pdb, "input", "1M_tokens")
    one = usd(a_in)
    _ev(adb, pdb, "t1", "failure"); _ev(adb, pdb, "t1", "success")           # one task, 2 attempts: cost 2*one, success
    _ev(adb, pdb, "t2", "success")                                          # cost one, success
    _ev(adb, pdb, "t3", "failure")                                          # cost one, failed
    _ev(adb, pdb, "t4", None)                                               # open
    e = US.record(adb, pdb, provider=prov, model="no-such-model", units=CO.tokens(inp=1), usage_quality="measured", task="t5"); US.set_outcome(adb, e, "success")
    r = [x for x in RE.per_task(adb) if x["model"] == mdl][0]
    assert (r["tasks"], r["succeeded"], r["failed"], r["open"]) == (4, 2, 1, 1) and r["success_rate"] == round(2 / 3, 4)
    assert r["firm_cost_all_tasks_microusd"] == 4 * one and r["cost_per_success_microusd"] == 2 * one and r["avg_cost_successful_task_microusd"] == int(3 * one / 2)
    other = [x for x in RE.per_task(adb) if x["model"] == "no-such-model"][0]
    assert other["tasks_with_unknown_cost"] == 1 and other["cost_per_success_microusd"] is None and other["sample_size_known_cost"] == 0   # never averaged as 0


def test_estimated_cost_never_enters_firm_figures(adb, pdb):
    _ev(adb, pdb, "t1", "success", q="estimated")
    r = RE.per_task(adb)[0]
    assert r["tasks_with_unknown_cost"] == 1 and r["cost_per_success_microusd"] is None
    h = RE.cost_history(adb)[0]
    assert h["firm_microusd"] == 0 and h["estimated_microusd"] > 0


def test_cost_history_groups_by_period_and_keeps_qualities_apart(adb, pdb):
    prov, mdl, a_in = price(pdb, "input", "1M_tokens")
    _ev(adb, pdb, "a", None, ts="2026-05-01T10:00:00+00:00"); _ev(adb, pdb, "b", None, ts="2026-05-01T11:00:00+00:00"); _ev(adb, pdb, "c", None, ts="2026-06-02T10:00:00+00:00", q="estimated")
    US.record(adb, pdb, provider=prov, model="zzz", units=CO.tokens(inp=1), usage_quality="measured", ts="2026-05-01T12:00:00+00:00")
    d = {(h["period"], h["provider"]): h for h in RE.cost_history(adb, group="day")}
    assert d[("2026-05-01", prov)]["events"] == 3 and d[("2026-05-01", prov)]["firm_microusd"] == 2 * usd(a_in) and d[("2026-05-01", prov)]["unknown_events"] == 1
    m = {h["period"]: h for h in RE.cost_history(adb, group="month")}
    assert m["2026-05"]["events"] == 3 and m["2026-06"]["estimated_microusd"] == usd(a_in) and m["2026-06"]["firm_microusd"] == 0
    assert len(RE.cost_history(adb, since="2026-06-01T00:00:00+00:00")) == 1


def test_provider_compare_puts_list_price_next_to_actual(adb, pdb):
    prov, mdl, a_in = price(pdb, "input", "1M_tokens")
    _ev(adb, pdb, "a", None)
    c = RE.provider_compare(adb, pdb)[0]
    assert c["provider"] == prov and c["firm_microusd"] == usd(a_in) and c["list_input_per_1M_usd"]["models"] >= 1 and c["list_input_per_1M_usd"]["min"] <= c["list_input_per_1M_usd"]["max"]


def test_report_routes(api):
    prov, model, a_in = price(_tariff(), "input", "1M_tokens")
    for outcome in ("success", "failure"):
        r = api.post("/v1/accounting/usage", json={"provider": prov, "model": model, "units": CO.tokens(inp=1_000_000), "usage_quality": "measured", "task": "t-" + outcome, "outcome": outcome}).json()
        assert r["cost_quality"] == "derived"
    assert api.get("/v1/accounting/report/history", params={"group": "month"}).json()[0]["events"] == 2
    t = api.get("/v1/accounting/report/per-task").json()[0]
    assert t["succeeded"] == 1 and t["failed"] == 1 and t["cost_per_success_microusd"] == 2 * usd(a_in)
    assert api.get("/v1/accounting/report/providers").json()[0]["provider"] == prov
    assert api.get("/v1/accounting/report/history", params={"group": "year"}).status_code == 422


# ----------------------------------------------------------------------------- capture from agent_events
def test_agent_event_usage_is_booked_with_its_quality_and_is_idempotent(adb, pdb):
    from tollgate.accounting import ingest as IN
    from tollgate.agent_events import AgentEvent, EventType, UsageKind
    prov, mdl, a_in = price(pdb, "input", "1M_tokens")
    def ev(i, kind, **kw):
        return AgentEvent(job_id="job-1", session_id="s-1", event_id=f"e{i}", event_type=EventType.USAGE, usage_kind=kind, tokens_in=1_000_000, tokens_out=0, **kw)
    r1 = IN.ingest_usage_event(adb, pdb, ev(1, UsageKind.MEASURED), provider=prov, model=mdl, account="")
    assert r1["booked"] and adb.execute("SELECT cost_microusd,cost_quality,usage_quality,task_id FROM usage_event WHERE event_id=?", (r1["event_id"],)).fetchone()[:] == (usd(a_in), "derived", "measured", "job-1")
    assert IN.ingest_usage_event(adb, pdb, ev(1, UsageKind.MEASURED), provider=prov, model=mdl) == {"booked": False, "reason": "duplicate", "event_id": r1["event_id"]}
    r2 = IN.ingest_usage_event(adb, pdb, ev(2, UsageKind.MEASURED, cost_microusd=777), provider=prov, model=mdl)
    assert adb.execute("SELECT cost_microusd,cost_quality FROM usage_event WHERE event_id=?", (r2["event_id"],)).fetchone()[:] == (777, "measured")          # own reported cost wins
    r3 = IN.ingest_usage_event(adb, pdb, ev(3, UsageKind.ESTIMATED), provider=prov, model=mdl)
    assert adb.execute("SELECT cost_quality FROM usage_event WHERE event_id=?", (r3["event_id"],)).fetchone()[0] == "estimated"
    r4 = IN.ingest_usage_event(adb, pdb, ev(4, UsageKind.UNKNOWN), provider=prov, model=mdl)
    assert adb.execute("SELECT cost_microusd,cost_quality FROM usage_event WHERE event_id=?", (r4["event_id"],)).fetchone()[:] == (None, "unknown")          # never 0
    stop = AgentEvent(job_id="job-1", session_id="s-1", event_id="e5", event_type=EventType.STOP, stop_reason="loop")
    assert IN.ingest_usage_event(adb, pdb, stop, provider=prov, model=mdl)["booked"] is False


# ----------------------------------------------------------------------------- dev-phase credentials + balances
def test_4allpass_references_resolve_only_while_the_dev_phase_flag_is_set(monkeypatch):
    from tollgate.accounting import credentials as CR
    monkeypatch.delenv("TOLLGATE_4ALLPASS_OPEN", raising=False)
    monkeypatch.setenv("TG_DEV_KEY", "sk-dev-1234567890abcdefghij")
    assert CR.present("env:TG_DEV_KEY") is True and CR.present("env:NOPE_X") is False
    assert CR.present("4allpass:TG_DEV_KEY") is None and CR.value("4allpass:TG_DEV_KEY") is None          # vault closed to us: unknown, never guessed
    monkeypatch.setenv("TOLLGATE_4ALLPASS_OPEN", "1")
    assert CR.present("4allpass:TG_DEV_KEY") is True and CR.value("4allpass:TG_DEV_KEY") == "sk-dev-1234567890abcdefghij" and CR.present("4allpass:ABSENT_KEY") is False
    assert "sk-dev-1234567890abcdefghij" not in str(AC.default_resolver("4allpass:TG_DEV_KEY"))              # presence only


def test_openrouter_balance_is_booked_measured_or_unknown_never_guessed(adb, pdb):
    from tollgate.accounting import balances as BA
    AC.add_account(adb, "or", "openrouter", "api", credential_ref="env:KEY_OR", pdb=pdb)
    r = BA.refresh_openrouter(adb, "or", credits_fn=lambda *, force_env: {"ok": True, "env": force_env, "limit_remaining": 7.25})
    assert r["quality"] == "measured" and r["remaining_microusd"] == 7_250_000
    c = US.credit_remaining(adb, "or")
    assert c["known"] and c["remaining_microusd"] == 7_250_000 and c["certain"] is True
    r2 = BA.refresh_openrouter(adb, "or", credits_fn=lambda *, force_env: {"ok": True, "env": force_env, "limit_remaining": None})
    assert r2["quality"] == "unknown" and US.credit_remaining(adb, "or")["known"] is False                  # uncapped key: no remaining credit exposed
    assert BA.refresh_openrouter(adb, "or", credits_fn=lambda *, force_env: {"ok": False}) == {"booked": False, "reason": "account credit unavailable"}
    assert adb.execute("SELECT COUNT(*) FROM balance_snapshot").fetchone()[0] == 2                          # a failed call books nothing


def test_balance_refresh_route_books_a_snapshot_and_refuses_other_providers(api, monkeypatch):
    import tollgate.openrouter as OR
    monkeypatch.setattr(OR, "credits", lambda *, force_env: {"ok": True, "env": force_env, "limit_remaining": 3.5})
    api.post("/v1/accounting/accounts", json={"account_id": "or", "provider_id": "openrouter", "access_kind": "api", "credential_ref": "env:X"})
    api.post("/v1/accounting/accounts", json={"account_id": "cl", "provider_id": "claude", "access_kind": "api"})
    assert api.post("/v1/accounting/balance/refresh/or").json()["remaining_microusd"] == 3_500_000
    assert api.get("/v1/accounting/credit/or").json()["remaining_microusd"] == 3_500_000
    assert api.post("/v1/accounting/balance/refresh/cl").status_code == 422 and api.post("/v1/accounting/balance/refresh/none").status_code == 404


def test_openrouter_refresh_uses_exact_named_account_without_fallback(api, monkeypatch):
    import tollgate.openrouter as OR

    env_a = "OPENROUTER_API_KEY"
    env_b = "OPENROUTER_API_KEY_GNOM_CONFIG"
    key_a = "fixture-account-a"
    key_b = "fixture-account-b"
    monkeypatch.setenv(env_a, key_a)
    monkeypatch.setenv(env_b, key_b)
    attempted = []

    def fake_http(method, url, *, headers):
        authorization = headers["Authorization"]
        remaining = {f"Bearer {key_a}": 1.25, f"Bearer {key_b}": 9.5}
        attempted.append(authorization)
        assert method == "GET" and url == f"{OR.BASE}/key"
        return {"ok": True, "status": 200, "data": {"data": {"limit_remaining": remaining[authorization]}}}

    monkeypatch.setattr(OR, "http_json", fake_http)
    records = (("a", f"env:{env_a}"), ("b", f"env:{env_b}"), ("vault", "4allpass:UNVERIFIED"))
    for account, ref in records:
        assert api.post("/v1/accounting/accounts", json={
            "account_id": account, "provider_id": "openrouter", "access_kind": "api",
            "credential_ref": ref,
        }).status_code == 200
    for account, expected in (("b", 9_500_000), ("a", 1_250_000)):
        assert api.post(f"/v1/accounting/balance/refresh/{account}").json()["remaining_microusd"] == expected
        assert api.get(f"/v1/accounting/credit/{account}").json()["remaining_microusd"] == expected

    monkeypatch.delenv(env_b)
    assert api.post("/v1/accounting/balance/refresh/b").json()["booked"] is False
    assert api.post("/v1/accounting/balance/refresh/vault").json()["booked"] is False
    assert attempted == [f"Bearer {key_b}", f"Bearer {key_a}"]


def test_openrouter_unproven_credit_is_never_booked_or_served(adb):
    from tollgate.accounting import balances as BA

    AC.add_account(adb, "a", "openrouter", "api", credential_ref="env:KEY_A")
    AC.add_account(adb, "b", "openrouter", "api", credential_ref="env:KEY_B")
    US.add_balance(adb, "b", amount_microusd=9_000_000, quality="measured", source="openrouter /key limit_remaining")
    assert US.credit_remaining(adb, "b") == {"known": False, "reason": "account credit unavailable"}
    assert BA.refresh_openrouter(adb, "b", credits_fn=lambda **_: {
        "ok": True, "env": "KEY_A", "limit_remaining": 9,
    })["booked"] is False
    assert adb.execute("SELECT COUNT(*) FROM balance_snapshot").fetchone()[0] == 1

    def switched_binding(*, force_env):
        assert force_env == "KEY_B"
        AC.update_account(adb, "b", credential_ref="env:KEY_C")
        return {"ok": True, "env": force_env, "limit_remaining": 7}

    assert BA.refresh_openrouter(adb, "b", credits_fn=switched_binding)["booked"] is False
    assert BA.refresh_openrouter(adb, "b", credits_fn=lambda *, force_env: {
        "ok": True, "env": force_env, "limit_remaining": 4,
    })["booked"] is True
    assert US.credit_remaining(adb, "b")["remaining_microusd"] == 4_000_000
    AC.update_account(adb, "b", credential_ref="env:KEY_A")
    assert US.credit_remaining(adb, "b") == {"known": False, "reason": "account credit unavailable"}

    def unexpected_probe(**_):
        pytest.fail("Ambiguous account reference was probed")

    assert BA.refresh_openrouter(adb, "b", credits_fn=unexpected_probe)["booked"] is False


def test_read_openrouter_balance_reuses_only_exact_bound_credit(adb, monkeypatch):
    from tollgate.accounting import balances

    path = adb.execute("PRAGMA database_list").fetchone()["file"]
    monkeypatch.setattr(balances.db, "db_path", lambda: Path(path))
    AC.add_account(adb, "a", "openrouter", "api", credential_ref="env:KEY_A")
    AC.add_account(adb, "b", "openrouter", "api", credential_ref="env:KEY_B")
    amounts = {"KEY_A": 11, "KEY_B": 4}

    def credits(*, force_env):
        return {"ok": True, "env": force_env, "limit_remaining": amounts[force_env]}

    balances.refresh_openrouter(adb, "a", credits)
    unavailable = {"account_id": "b", "status": "unavailable"}
    assert balances.read_openrouter_balance("b", credential_ref="env:KEY_B") == unavailable

    balances.refresh_openrouter(adb, "b", credits)
    status = balances.read_openrouter_balance("b", credential_ref="env:KEY_B")
    assert status["account_id"] == "b" and status["remaining_microusd"] == 4_000_000
    assert status["currency"] == "USD" and status["certain"] is True
    assert balances.read_openrouter_balance("b", credential_ref="env:KEY_A") == unavailable
    US.add_balance(adb, "b", amount_microusd=11_000_000, quality="measured", source="manual")
    adb.commit()
    assert balances.read_openrouter_balance("b", credential_ref="env:KEY_B") == unavailable

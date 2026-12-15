"""T04: usage recording, remaining credit, quotas. Measured / observed / estimated / unknown stay apart everywhere."""
from __future__ import annotations

import datetime
import json
import re
import sqlite3
from decimal import Decimal

from tollgate.accounting import accounts, costing
from tollgate.accounting.db import QUALITIES, now


class UsageError(ValueError):
    pass


def record(adb: sqlite3.Connection, pdb, *, provider: str, model: str = "", units: dict, usage_quality: str, account: str = "", consumer: str = "",
           project: str = "", task: str = "", agent: str = "", outcome: str | None = None, duration_ms: int | None = None, evidence: str = "",
           reported_microusd: int | None = None, variant: str = "", ts: str | None = None) -> int:
    if usage_quality not in QUALITIES:
        raise UsageError("usage_quality must be measured|observed|estimated|unknown")
    acct = adb.execute("SELECT access_kind,plan_id FROM account WHERE account_id=?", (account,)).fetchone() if account else None
    if acct and acct["access_kind"] == "subscription":              # flat plan: no marginal cost, still counts against quotas
        c = {"microusd": 0, "floor": 0, "quality": "derived", "basis": f"subscription:{acct['plan_id']}"}
    elif pdb is None:
        c = {"microusd": None, "floor": 0, "quality": "unknown", "basis": "no tariff data"}
    else:
        c = costing.cost(pdb, provider, model, units, usage_quality, variant=variant, reported_microusd=reported_microusd)
    cur = adb.execute("INSERT INTO usage_event(ts,provider_id,model_id,account_id,consumer,project_id,task_id,agent_id,units,usage_quality,cost_microusd,cost_floor_microusd,cost_quality,price_basis,outcome,duration_ms,evidence_ref) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (ts or now(), provider, model, account, consumer, project, task, agent, json.dumps(units, sort_keys=True), usage_quality,
                       c["microusd"], c["floor"], c["quality"], c["basis"], outcome, duration_ms, evidence))
    return cur.lastrowid


def set_outcome(adb, event_id: int, outcome: str) -> None:
    """Result of the task the usage belonged to (success/failure) - can be set once (feeds T08 / K07)."""
    if outcome not in ("success", "failure"):
        raise UsageError("outcome must be success|failure")
    n = adb.execute("UPDATE usage_event SET outcome=? WHERE event_id=? AND outcome IS NULL", (outcome, event_id)).rowcount
    if not n:
        raise UsageError("unknown event or outcome already set")


def add_balance(adb, account: str, *, amount_microusd: int | None, quality: str, kind: str = "credit", source: str = "", as_of: str | None = None, currency: str = "USD") -> int:
    if quality not in QUALITIES or (amount_microusd is None) != (quality == "unknown"):
        raise UsageError("unknown balance must be quality 'unknown' without an amount; a known one needs a real quality")
    return adb.execute("INSERT INTO balance_snapshot(account_id,as_of,kind,amount_microusd,currency,quality,source) VALUES(?,?,?,?,?,?,?)",
                       (account, as_of or now(), kind, amount_microusd, currency, quality, source)).lastrowid


def credit_remaining(adb, account: str, *, expected_source: str | None = None) -> dict:
    """Last credit snapshot minus what was spent since. Uncertain whenever spend since then contains unknown/estimated costs."""
    s = adb.execute("SELECT * FROM balance_snapshot WHERE account_id=? AND kind='credit' ORDER BY as_of DESC, snap_id DESC LIMIT 1", (account,)).fetchone()
    if not s:
        return {"known": False, "reason": "no balance snapshot"}
    if expected_source is not None and (s["source"] != expected_source or s["currency"] != "USD"):
        return {"known": False, "reason": "account credit unavailable"}
    if s["source"] == accounts.LEGACY_OPENROUTER_CREDIT_SOURCE:
        return {"known": False, "reason": "account credit unavailable"}
    if s["source"].startswith(accounts.OPENROUTER_CREDIT_SOURCE):
        binding = accounts.openrouter_credit_binding(adb, account)
        if binding is None or binding[1] != s["source"]:
            return {"known": False, "reason": "account credit unavailable"}
    ev = adb.execute("SELECT cost_quality, COUNT(*) n, COALESCE(SUM(cost_microusd),0) known, COALESCE(SUM(cost_floor_microusd),0) floor FROM usage_event WHERE account_id=? AND ts>? GROUP BY cost_quality", (account, s["as_of"])).fetchall()
    by = {r["cost_quality"]: r for r in ev}
    unknown_n = by["unknown"]["n"] if "unknown" in by else 0
    estimated = by["estimated"]["known"] if "estimated" in by else 0
    firm = sum(r["known"] for k, r in by.items() if k in ("measured", "derived"))
    out = {"as_of": s["as_of"], "snapshot_microusd": s["amount_microusd"], "snapshot_quality": s["quality"], "spent_since_firm_microusd": firm,
           "spent_since_estimated_microusd": estimated, "events_since_unknown_cost": unknown_n, "events_since_unknown_floor_microusd": by["unknown"]["floor"] if "unknown" in by else 0}
    if s["amount_microusd"] is None:
        return {**out, "known": False, "remaining_microusd": None, "reason": "snapshot unknown"}
    out["remaining_microusd"] = s["amount_microusd"] - firm                 # only firm spend is subtracted
    out["remaining_upper_microusd"] = out["remaining_microusd"]
    out["remaining_lower_microusd"] = out["remaining_microusd"] - estimated - (out["events_since_unknown_floor_microusd"])
    out["certain"] = unknown_n == 0 and not estimated and s["quality"] in ("measured", "observed")
    out["known"] = True
    return out


_DUR = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?\Z")


def window_seconds(win: str | None) -> int | None:
    """ISO-8601 duration (PT1M, PT5H, P1D, P7D) -> seconds; None for 'P1M'/'calendar'/unknown."""
    m = _DUR.fullmatch(win or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _units_to_tokens(units_json: str) -> Decimal:
    t = Decimal(0)
    for comp, u in json.loads(units_json).items():
        fam = costing.UNITS.get(u["unit"])
        if comp in ("input", "output") and fam and fam[0] == "tokens":
            t += Decimal(str(u["quantity"])) * fam[1]
    return t


def quota_view(adb, pdb, provider: str, now_ts: datetime.datetime | None = None) -> list[dict]:
    """Published limits for a provider with what we MEASURED in the window. Unknown windows/metrics stay unknown."""
    n = now_ts or datetime.datetime.now(datetime.timezone.utc)
    out = []
    for r in pdb.execute("SELECT scope,scope_id,metric,win,value,reset_rule,status FROM limit_rule WHERE provider_id=? AND rev_to IS NULL AND value IS NOT NULL", (provider,)):
        item = {"scope": r["scope"], "metric": r["metric"], "window": r["win"], "limit": r["value"], "reset_rule": r["reset_rule"], "limit_status": r["status"], "used": None, "remaining": None, "certain": False}
        secs = window_seconds(r["win"])
        if r["metric"] in ("requests", "tokens") and secs:
            since = (n - datetime.timedelta(seconds=secs)).isoformat()
            evs = adb.execute("SELECT units,usage_quality FROM usage_event WHERE provider_id=? AND ts>=?", (provider, since)).fetchall()
            used = Decimal(len(evs)) if r["metric"] == "requests" else sum((_units_to_tokens(e["units"]) for e in evs), Decimal(0))
            uncertain = sum(1 for e in evs if e["usage_quality"] in ("estimated", "unknown"))
            item.update(used=int(used), uncertain_events=uncertain, remaining=int(Decimal(str(r["value"])) - used), certain=uncertain == 0)
        out.append(item)
    return out

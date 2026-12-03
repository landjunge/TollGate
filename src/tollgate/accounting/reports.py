"""T08: evaluations. Cost history, provider/model comparison, actual cost per SUCCESSFUL task.

Everything keeps measured/derived (firm), estimated and unknown apart. Averages are computed from firm data only and carry
their sample size; tasks touched by an unknown-cost event are counted separately and never averaged as zero.
"""
from __future__ import annotations

import sqlite3


def cost_history(adb: sqlite3.Connection, *, group: str = "day", since: str | None = None, provider: str | None = None) -> list[dict]:
    fmt = {"day": "%Y-%m-%d", "month": "%Y-%m"}[group]
    q = ("SELECT strftime(?,ts) period, provider_id, COUNT(*) events, "
         "COALESCE(SUM(CASE WHEN cost_quality IN ('measured','derived') THEN cost_microusd END),0) firm, "
         "COALESCE(SUM(CASE WHEN cost_quality='estimated' THEN cost_microusd END),0) estimated, "
         "SUM(cost_quality='unknown') unknown_events, COALESCE(SUM(CASE WHEN cost_quality='unknown' THEN cost_floor_microusd END),0) unknown_floor "
         "FROM usage_event WHERE 1=1")
    a: list = [fmt]
    if since:
        q += " AND ts>=?"
        a.append(since)
    if provider:
        q += " AND provider_id=?"
        a.append(provider)
    return [{"period": r["period"], "provider": r["provider_id"], "events": r["events"], "firm_microusd": r["firm"], "estimated_microusd": r["estimated"],
             "unknown_events": r["unknown_events"], "unknown_floor_microusd": r["unknown_floor"]} for r in adb.execute(q + " GROUP BY period, provider_id ORDER BY period, provider_id", a)]


def _task_rows(adb, provider=None):
    q = "SELECT provider_id,model_id,task_id,ts,cost_microusd,cost_quality,outcome,duration_ms FROM usage_event WHERE task_id!=''"
    a: list = []
    if provider:
        q += " AND provider_id=?"
        a.append(provider)
    return adb.execute(q + " ORDER BY ts, event_id", a).fetchall()


def per_task(adb, provider: str | None = None) -> list[dict]:
    """One row per (provider, model): what a SUCCESSFUL task really cost, failed attempts included. Open tasks are counted, not costed."""
    tasks: dict = {}
    for r in _task_rows(adb, provider):
        t = tasks.setdefault((r["provider_id"], r["model_id"], r["task_id"]), {"firm": 0, "unknown": False, "outcome": None, "ms": 0, "events": 0})
        t["events"] += 1
        t["ms"] += r["duration_ms"] or 0
        if r["cost_quality"] == "unknown":
            t["unknown"] = True
        elif r["cost_quality"] in ("measured", "derived"):
            t["firm"] += r["cost_microusd"]
        else:                                                   # estimated cost: not firm; marks the task as not fully known
            t["unknown"] = True
        if r["outcome"]:
            t["outcome"] = r["outcome"]                         # the latest reported outcome decides
    out: dict = {}
    for (prov, model, _), t in tasks.items():
        o = out.setdefault((prov, model), {"provider": prov, "model": model, "tasks": 0, "succeeded": 0, "failed": 0, "open": 0, "tasks_with_unknown_cost": 0,
                                          "_firm_all": 0, "_firm_ok": 0, "_n_known_all": 0, "_n_known_ok": 0, "_ms_ok": 0, "_n_ms_ok": 0})
        o["tasks"] += 1
        o["succeeded" if t["outcome"] == "success" else ("failed" if t["outcome"] == "failure" else "open")] += 1
        if t["outcome"] is None:
            continue                                            # unresolved task: its spend is not attributed to success or failure yet
        if t["unknown"]:
            o["tasks_with_unknown_cost"] += 1
            continue
        o["_firm_all"] += t["firm"]; o["_n_known_all"] += 1
        if t["outcome"] == "success":
            o["_firm_ok"] += t["firm"]; o["_n_known_ok"] += 1
            if t["ms"]:
                o["_ms_ok"] += t["ms"]; o["_n_ms_ok"] += 1
    res = []
    for o in out.values():
        ok_n, all_n = o.pop("_n_known_ok"), o.pop("_n_known_all")
        firm_all, firm_ok, ms_ok, n_ms = o.pop("_firm_all"), o.pop("_firm_ok"), o.pop("_ms_ok"), o.pop("_n_ms_ok")
        o["success_rate"] = round(o["succeeded"] / (o["succeeded"] + o["failed"]), 4) if (o["succeeded"] + o["failed"]) else None
        o["firm_cost_all_tasks_microusd"] = firm_all if all_n else None
        o["cost_per_success_microusd"] = int(firm_all / ok_n) if ok_n else None       # all firm spend (failures included) / successful tasks
        o["avg_cost_successful_task_microusd"] = int(firm_ok / ok_n) if ok_n else None
        o["avg_duration_successful_task_ms"] = int(ms_ok / n_ms) if n_ms else None
        o["sample_size_known_cost"] = all_n
        res.append(o)
    return sorted(res, key=lambda r: (r["provider"], r["model"]))


def provider_compare(adb, pdb=None) -> list[dict]:
    """Per provider: firm spend, usage, list price per 1M tokens (tariff copy) next to what was actually paid per 1M tokens."""
    rows = adb.execute("SELECT provider_id, COUNT(*) events, SUM(cost_quality IN ('measured','derived')) firm_events, "
                       "COALESCE(SUM(CASE WHEN cost_quality IN ('measured','derived') THEN cost_microusd END),0) firm, SUM(cost_quality='unknown') unknown_events "
                       "FROM usage_event GROUP BY provider_id ORDER BY provider_id").fetchall()
    out = []
    for r in rows:
        item = {"provider": r["provider_id"], "events": r["events"], "firm_events": r["firm_events"], "firm_microusd": r["firm"], "unknown_events": r["unknown_events"]}
        if pdb is not None:
            p = pdb.execute("SELECT MIN(CAST(amount AS REAL)) lo, MAX(CAST(amount AS REAL)) hi, COUNT(*) n FROM v_price WHERE provider_id=? AND component='input' AND unit='1M_tokens' AND amount IS NOT NULL", (r["provider_id"],)).fetchone()
            item["list_input_per_1M_usd"] = {"min": p["lo"], "max": p["hi"], "models": p["n"]} if p["n"] else None
        out.append(item)
    return out

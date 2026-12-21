"""T06: spending limits, warnings, optional hard stops. A hard stop exists only if the owner configured mode='hard'.

Spend is split: firm (measured/derived) vs estimated vs unknown-cost events. Warnings use firm+estimated (conservative);
unknown spend is reported, never invented. Nothing here throttles by itself: `check()` is advice for the caller,
`workflow_control` stays the atomic reservation contract for parallel agents.
"""
from __future__ import annotations

import datetime
import sqlite3

from tollgate.accounting.db import now


class BudgetError(ValueError):
    pass


def set_policy(adb, scope: str, limit_microusd: int, *, scope_id: str = "", win: str = "month", warn_ratio: float = 0.8, mode: str = "warn") -> int:
    if scope == "global" and scope_id:
        raise BudgetError("global scope has no id")
    if scope != "global" and not scope_id:
        raise BudgetError(f"{scope} scope needs an id")
    try:
        adb.execute("INSERT INTO budget_policy(scope,scope_id,win,limit_microusd,warn_ratio,mode,enabled) VALUES(?,?,?,?,?,?,1) "
                    "ON CONFLICT(scope,scope_id,win) DO UPDATE SET limit_microusd=excluded.limit_microusd,warn_ratio=excluded.warn_ratio,mode=excluded.mode,enabled=1",
                    (scope, scope_id, win, limit_microusd, warn_ratio, mode))
    except sqlite3.IntegrityError as e:
        raise BudgetError(str(e)) from None
    return adb.execute("SELECT policy_id FROM budget_policy WHERE scope=? AND scope_id=? AND win=?", (scope, scope_id, win)).fetchone()[0]


def period_bounds(win: str, n: datetime.datetime) -> tuple[str, str, str]:
    if win == "day":
        s = n.replace(hour=0, minute=0, second=0, microsecond=0)
        e = s + datetime.timedelta(days=1)
        return s.isoformat(), e.isoformat(), s.date().isoformat()
    s = n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    e = (s + datetime.timedelta(days=32)).replace(day=1)
    return s.isoformat(), e.isoformat(), s.strftime("%Y-%m")


_COL = {"global": None, "provider": "provider_id", "account": "account_id", "project": "project_id"}


def spend(adb, scope: str, scope_id: str, win: str, n: datetime.datetime | None = None) -> dict:
    n = n or datetime.datetime.now(datetime.timezone.utc)
    start, end, period = period_bounds(win, n)
    q, a = "SELECT cost_quality,COUNT(*) c,COALESCE(SUM(cost_microusd),0) s,COALESCE(SUM(cost_floor_microusd),0) f FROM usage_event WHERE ts>=? AND ts<?", [start, end]
    if _COL[scope]:
        q += f" AND {_COL[scope]}=?"
        a.append(scope_id)
    by = {r["cost_quality"]: r for r in adb.execute(q + " GROUP BY cost_quality", a)}
    g = lambda k, col: by[k][col] if k in by else 0  # noqa: E731
    return {"period": period, "resets_at": end, "firm_microusd": g("measured", "s") + g("derived", "s"), "estimated_microusd": g("estimated", "s"),
            "unknown_events": g("unknown", "c"), "unknown_floor_microusd": g("unknown", "f")}


def evaluate(adb, n: datetime.datetime | None = None, *, record_alerts: bool = True) -> list[dict]:
    """State of every enabled policy: ok | warn | exceeded (+ whether it would stop, only for mode='hard')."""
    out = []
    for p in adb.execute("SELECT * FROM budget_policy WHERE enabled=1 ORDER BY policy_id").fetchall():
        sp = spend(adb, p["scope"], p["scope_id"], p["win"], n)
        used = sp["firm_microusd"] + sp["estimated_microusd"] + sp["unknown_floor_microusd"]    # conservative: everything we know at least
        state = "exceeded" if used >= p["limit_microusd"] else ("warn" if used >= p["warn_ratio"] * p["limit_microusd"] else "ok")
        row = {"policy_id": p["policy_id"], "scope": p["scope"], "scope_id": p["scope_id"], "window": p["win"], "limit_microusd": p["limit_microusd"], "mode": p["mode"],
               "warn_ratio": p["warn_ratio"], "state": state, "stop": state == "exceeded" and p["mode"] == "hard", "used_at_least_microusd": used, **sp}
        if record_alerts and state != "ok":
            adb.execute("INSERT OR IGNORE INTO budget_alert(policy_id,period,level,created_at,detail) VALUES(?,?,?,?,?)",
                        (p["policy_id"], sp["period"], state, now(), f"used at least {used} of {p['limit_microusd']} microUSD"))
        out.append(row)
    return out


def check(adb, *, provider: str = "", account: str = "", project: str = "", n: datetime.datetime | None = None) -> dict:
    """Advice for one call: which policies apply, their state, and whether an owner-configured hard stop says no."""
    rel = [r for r in evaluate(adb, n) if r["scope"] == "global" or (r["scope"] == "provider" and r["scope_id"] == provider)
           or (r["scope"] == "account" and r["scope_id"] == account) or (r["scope"] == "project" and r["scope_id"] == project)]
    stop = [r for r in rel if r["stop"]]
    return {"allowed": not stop, "reasons": [f"{r['scope']}:{r['scope_id'] or '*'} {r['window']} limit reached" for r in stop], "policies": rel,
            "warnings": [r for r in rel if r["state"] in ("warn", "exceeded")]}

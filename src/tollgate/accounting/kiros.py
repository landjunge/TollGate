"""K01–K07: the TollGate side of the KirOS contract `tollgate.kiros.v1`.

Responsibility split (plan entry 80): TollGate supplies cost and resource INFORMATION and records outcomes; KirOS decides
which model/agent to use. Nothing here selects, assigns or blocks: every answer says what is known, what is measured,
what is estimated and what is unknown. Read-only except `report_outcome`.
"""
from __future__ import annotations

import json
import re
import sqlite3

from tollgate.accounting import accounts as AC, budget as BU, costing, reports, usage

CONTRACT = "tollgate.kiros.v1"
LOW_RATIO = 0.10


def _models(pdb, provider: str | None = None):
    q, a = "SELECT provider_id,model_id,capabilities,context_tokens,max_output_tokens,lifecycle_state,retire_on,successor,status FROM v_model", []
    if provider:
        q += " WHERE provider_id=?"
        a.append(provider)
    return pdb.execute(q + " ORDER BY 1,2", a).fetchall()


def _caps(row) -> list[str] | None:
    try:
        v = json.loads(row["capabilities"]) if row["capabilities"] else None
    except ValueError:
        return None
    return sorted(v) if isinstance(v, list) else None


def _retired(row) -> bool:
    return (row["lifecycle_state"] or "").lower() in ("retired", "shutdown", "deprecated_removed")


# ----------------------------------------------------------------------------- K02 resources
def resources(adb, pdb, sync_status: dict | None = None, resolver=AC.default_resolver, max_models: int = 300) -> dict:
    """What KirOS may count on right now: accounts, credit, quotas, models. Quality and certainty on every number."""
    out = {"contract": CONTRACT, "sync": sync_status, "accounts": [], "providers_without_account": []}
    have = set()
    for a in AC.list_accounts(adb, pdb, resolver):
        if not a["enabled"]:
            continue
        have.add(a["provider_id"])
        cr = usage.credit_remaining(adb, a["account_id"])
        quotas = [q for q in usage.quota_view(adb, pdb, a["provider_id"]) if q["limit"] is not None]
        models = [m for m in _models(pdb, a["provider_id"]) if not _retired(m)]
        out["accounts"].append({
            "account_id": a["account_id"], "provider": a["provider_id"], "access": a["access_kind"], "plan": a.get("plan"),
            "credential": a["credential"],                          # present: true/false/null(unknown) - never the key
            "credit": {"known": cr["known"], "remaining_microusd": cr.get("remaining_microusd"), "certain": cr.get("certain", False), "as_of": cr.get("as_of"),
                       "remaining_lower_microusd": cr.get("remaining_lower_microusd")},
            "quotas": [{"metric": q["metric"], "window": q["window"], "limit": q["limit"], "used": q["used"], "remaining": q["remaining"], "certain": q["certain"], "reset_rule": q["reset_rule"]} for q in quotas],
            "models": [m["model_id"] for m in models[:max_models]], "models_total": len(models)})
    for r in pdb.execute("SELECT provider_id FROM provider ORDER BY 1"):
        if r[0] not in have:
            out["providers_without_account"].append(r[0])
    return out


# ----------------------------------------------------------------------------- K03 capabilities
def capabilities(pdb, need: list[str] | None = None, provider: str | None = None, min_context: int | None = None) -> dict:
    """Models whose PUBLISHED capabilities cover `need`. Models with unknown capabilities are listed apart, never assumed to match."""
    need_s = set(need or [])
    matches, unknown = [], []
    for m in _models(pdb, provider):
        if _retired(m):
            continue
        caps = _caps(m)
        item = {"provider": m["provider_id"], "model": m["model_id"], "capabilities": caps, "context_tokens": m["context_tokens"], "max_output_tokens": m["max_output_tokens"],
                "lifecycle": m["lifecycle_state"], "retire_on": m["retire_on"], "successor": m["successor"], "data_status": m["status"]}
        if caps is None:
            unknown.append(item)
        elif need_s <= set(caps) and (min_context is None or (m["context_tokens"] or 0) >= min_context):
            matches.append(item)
    return {"contract": CONTRACT, "need": sorted(need_s), "matches": matches, "unknown_capabilities": unknown,
            "note": "capabilities are published claims, not measured quality; use experience (estimate) for outcomes"}


# ----------------------------------------------------------------------------- K04 economics
def _experience(adb, provider, model):
    for r in reports.per_task(adb, provider):
        if r["model"] == model:
            return {"tasks": r["tasks"], "succeeded": r["succeeded"], "failed": r["failed"], "success_rate": r["success_rate"],
                    "cost_per_success_microusd": r["cost_per_success_microusd"], "avg_duration_successful_ms": r["avg_duration_successful_task_ms"],
                    "sample_size_known_cost": r["sample_size_known_cost"]}
    return {"tasks": 0, "succeeded": 0, "failed": 0, "success_rate": None, "cost_per_success_microusd": None, "avg_duration_successful_ms": None, "sample_size_known_cost": 0}


def _availability(adb, pdb, provider):
    accts = [a for a in adb.execute("SELECT account_id FROM account WHERE provider_id=? AND enabled=1", (provider,))]
    status, why = ("ok" if accts else "no_account"), []
    for q in usage.quota_view(adb, pdb, provider):
        if q["remaining"] is not None and q["certain"] and q["remaining"] <= 0:
            status, why = "quota_exhausted", why + [f"{q['metric']} {q['window']}"]
    return {"status": status, "accounts": len(accts), "exhausted": why}


def estimate(adb, pdb, candidates: list[dict], profile: dict) -> dict:
    """Comparable numbers per candidate: planned cost (list price x planned tokens, quality 'estimated'), what past outcomes measured,
    availability. TollGate does NOT rank for you beyond `by_planned_cost`, an ordering of the one number we can compute."""
    units = costing.tokens(int(profile.get("tokens_in", 0)), int(profile.get("tokens_out", 0)), int(profile.get("cache_read", 0)), int(profile.get("cache_write", 0)))
    out = []
    for c in candidates:
        cost = costing.cost(pdb, c["provider"], c["model"], units, "estimated", variant=c.get("variant", ""))
        ex = _experience(adb, c["provider"], c["model"])
        out.append({"provider": c["provider"], "model": c["model"], "planned_cost": {"microusd": cost["microusd"], "floor_microusd": cost["floor"], "quality": cost["quality"], "basis": cost["basis"]},
                    "experience": ex, "availability": _availability(adb, pdb, c["provider"]),
                    "quality_basis": f"measured outcomes of {ex['succeeded'] + ex['failed']} finished task(s)" if ex["success_rate"] is not None else "unknown (no finished tasks recorded)"})
    order = sorted(range(len(out)), key=lambda i: (out[i]["planned_cost"]["microusd"] is None, out[i]["planned_cost"]["microusd"] or 0))
    return {"contract": CONTRACT, "profile": profile, "candidates": out, "by_planned_cost": order}


# ----------------------------------------------------------------------------- K05 team feasibility
def team_feasibility(adb, pdb, members: list[dict], budget_microusd: int | None = None) -> dict:
    """Can these members run together with the resources we know? Information for KirOS's composition decision."""
    rows, total, unknown = [], 0, 0
    per_provider: dict = {}
    for m in members:
        e = estimate(adb, pdb, [{"provider": m["provider"], "model": m["model"]}], {"tokens_in": m.get("tokens_in", 0), "tokens_out": m.get("tokens_out", 0)})["candidates"][0]
        cost = e["planned_cost"]["microusd"]
        if cost is None:
            unknown += 1
        else:
            total += cost
        per_provider[m["provider"]] = per_provider.get(m["provider"], 0) + 1
        rows.append({"role": m.get("role", ""), "provider": m["provider"], "model": m["model"], "planned_cost_microusd": cost, "availability": e["availability"]["status"]})
    issues = []
    for prov, n in per_provider.items():
        for r in pdb.execute("SELECT value,win FROM limit_rule WHERE provider_id=? AND metric='concurrency' AND rev_to IS NULL AND value IS NOT NULL", (prov,)):
            if n > r["value"]:
                issues.append({"provider": prov, "issue": "concurrency_limit_exceeded", "members": n, "limit": r["value"]})
    for r in rows:
        if r["availability"] != "ok":
            issues.append({"provider": r["provider"], "issue": r["availability"]})
    fits = None if (unknown or budget_microusd is None) else total <= budget_microusd
    return {"contract": CONTRACT, "members": rows, "planned_total_known_microusd": total, "members_with_unknown_cost": unknown, "budget_microusd": budget_microusd,
            "fits_budget": fits, "issues": issues}


# ----------------------------------------------------------------------------- K06 runtime
def runtime(adb, pdb, *, provider: str, model: str = "", account: str = "", project: str = "", profile: dict | None = None, sync_status: dict | None = None) -> dict:
    """Signals while a task runs: budget state, quota/credit headroom, stale data and cheaper-looking alternatives (information, not an order)."""
    chk = BU.check(adb, provider=provider, account=account, project=project)
    sig = []
    if any(w["state"] == "warn" for w in chk["warnings"]):
        sig.append("budget_warn")
    if any(w["state"] == "exceeded" for w in chk["warnings"]):
        sig.append("budget_exceeded")
    if not chk["allowed"]:
        sig.append("owner_hard_stop")
    quotas = usage.quota_view(adb, pdb, provider)
    for q in quotas:
        if q["remaining"] is not None and q["certain"] and q["limit"] and q["remaining"] <= LOW_RATIO * q["limit"]:
            sig.append(f"quota_low:{q['metric']}:{q['window']}")
    cr = usage.credit_remaining(adb, account) if account else {"known": False}
    if cr.get("known") and cr.get("snapshot_microusd") and cr["remaining_microusd"] <= LOW_RATIO * cr["snapshot_microusd"]:
        sig.append("credit_low")
    if sync_status and sync_status.get("stale_warning"):
        sig.append("provider_data_stale")
    alts = []
    if model and profile:
        row = next((m for m in _models(pdb, provider) if m["model_id"] == model), None)
        need = _caps(row) if row else None
        if need:
            cands = [{"provider": m["provider"], "model": m["model"]} for m in capabilities(pdb, need)["matches"] if (m["provider"], m["model"]) != (provider, model)]
            est = estimate(adb, pdb, [{"provider": provider, "model": model}] + cands[:150], profile)
            base = est["candidates"][0]["planned_cost"]["microusd"]
            for i in est["by_planned_cost"]:
                c = est["candidates"][i]
                if i and base is not None and c["planned_cost"]["microusd"] is not None and c["planned_cost"]["microusd"] < base and c["availability"]["status"] == "ok":
                    alts.append({"provider": c["provider"], "model": c["model"], "planned_cost_microusd": c["planned_cost"]["microusd"], "experience_success_rate": c["experience"]["success_rate"],
                                 "same_published_capabilities": True})
                if len(alts) >= 5:
                    break
    return {"contract": CONTRACT, "signals": sig, "budget": {"allowed": chk["allowed"], "warnings": chk["warnings"]}, "credit": cr, "quotas": quotas, "alternatives": alts}


# ----------------------------------------------------------------------------- K07 outcomes
def report_outcome(adb, pdb, o: dict) -> dict:
    """KirOS reports what a finished task really cost/took and whether it worked. Idempotent per `evidence_ref`."""
    for k in ("task_id", "provider", "model", "success", "evidence_ref"):
        if o.get(k) in (None, ""):
            raise usage.UsageError(f"missing {k}")
    work_id = o.get("work_id")
    if work_id is None:
        return _record_outcome(adb, pdb, o)
    if not isinstance(work_id, str) or not re.fullmatch(r"tw-[0-9a-f]{32}", work_id):
        raise usage.UsageError("invalid work_id")

    # Keep the original v1 ledger and its evidence key intact. Only the first
    # report may supply provenance. A retry can never attach it retroactively.
    nested = adb.in_transaction
    adb.execute("SAVEPOINT kiros_origin" if nested else "BEGIN IMMEDIATE")
    try:
        result = _record_outcome(adb, pdb, o)
        event_id = result["event_id"]
        if result["duplicate"]:
            exists = adb.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kiros_work_origin'"
            ).fetchone()
            original = exists and adb.execute(
                "SELECT work_id FROM kiros_work_origin WHERE event_id=?", (event_id,)
            ).fetchone()
            if not original:
                result["work_id_status"] = "unbound"
            elif original[0] != work_id:
                result["work_id_status"] = "conflict"
            else:
                result["work_id"] = work_id
        else:
            adb.execute(
                "CREATE TABLE IF NOT EXISTS kiros_work_origin ("
                "event_id INTEGER PRIMARY KEY REFERENCES usage_event(event_id), "
                "work_id TEXT NOT NULL)"
            )
            adb.execute("INSERT INTO kiros_work_origin(event_id, work_id) VALUES (?, ?)",
                        (event_id, work_id))
            result["work_id"] = work_id
        adb.execute("RELEASE kiros_origin" if nested else "COMMIT")
        return result
    except BaseException:
        if nested:
            adb.execute("ROLLBACK TO kiros_origin")
            adb.execute("RELEASE kiros_origin")
        elif adb.in_transaction:
            adb.execute("ROLLBACK")
        raise


def _record_outcome(adb, pdb, o: dict) -> dict:
    ev = adb.execute("SELECT event_id,outcome FROM usage_event WHERE evidence_ref=?", (o["evidence_ref"],)).fetchone()
    want = "success" if o["success"] else "failure"
    if ev:
        if ev["outcome"] != want:
            raise usage.UsageError("evidence_ref already used with a different outcome")
        return {"contract": CONTRACT, "event_id": ev["event_id"], "duplicate": True}
    has_usage = bool(o.get("tokens_in") or o.get("tokens_out"))
    units = costing.tokens(int(o.get("tokens_in") or 0), int(o.get("tokens_out") or 0)) if has_usage else {}
    quality = "measured" if (has_usage or o.get("reported_microusd") is not None) else "unknown"
    eid = usage.record(adb, pdb, provider=o["provider"], model=o["model"], units=units, usage_quality=quality, account=o.get("account", ""), consumer=o.get("consumer", "kiros"),
                       project=o.get("project", ""), task=o["task_id"], agent=o.get("agent", ""), outcome=want, duration_ms=o.get("duration_ms"), evidence=o["evidence_ref"],
                       reported_microusd=o.get("reported_microusd"))
    r = adb.execute("SELECT cost_microusd,cost_floor_microusd,cost_quality FROM usage_event WHERE event_id=?", (eid,)).fetchone()
    return {"contract": CONTRACT, "event_id": eid, "duplicate": False, "cost_microusd": r["cost_microusd"], "cost_floor_microusd": r["cost_floor_microusd"], "cost_quality": r["cost_quality"]}

"""Update pipeline (U02–U06): fetch -> hash -> unchanged? -> extract -> validate -> diff -> plausibility -> apply|hold|invalid|unreachable.

Rules: last valid data is never deleted or overwritten by a failed run; implausible changes are held, not applied;
models missing from a source are reported, never closed automatically; one run = at most one revision.
"""
from __future__ import annotations

import datetime
import json
import sqlite3
from decimal import Decimal, InvalidOperation
from typing import Callable

from tollgate.hausmeister.adapters import REGISTRY, Offer, SourceAdapter
from tollgate.hausmeister.fetch import fetch_raw
from tollgate.providerdb.store import ProviderDBError, _now, current_rev, open_revision, replace_price_row

UP_X, DOWN_X = Decimal(3), Decimal("0.5")      # > +300 % or < -50 % -> hold for confirmation (data-quality gate, not a throttle)
_J = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)  # noqa: E731


def ensure_source(db: sqlite3.Connection, a: SourceAdapter) -> None:
    """Make the adapter's source known to the database (source row + schedule). Idempotent."""
    if not db.execute("SELECT 1 FROM provider WHERE provider_id=?", (a.provider_id,)).fetchone():
        raise ProviderDBError(f"unknown provider {a.provider_id}")
    if not db.execute("SELECT 1 FROM source WHERE provider_id=? AND source_id=?", (a.provider_id, a.source_id)).fetchone():
        db.execute("INSERT INTO source(source_id,provider_id,url,kind,update_mechanism,rev_from) VALUES(?,?,?,?,?,?)",
                   (a.source_id, a.provider_id, a.url, a.kind, "machine-readable API" if a.tier == "T1" else "page; hash + diff only", current_rev(db)))
    db.execute("INSERT OR IGNORE INTO schedule(provider_id,source_id,interval_s,enabled,tier) VALUES(?,?,?,1,?)", (a.provider_id, a.source_id, a.interval_s, a.tier))


def _event(db, run, level, kind, prov, ref, msg):
    db.execute("INSERT INTO update_event(run_id,level,kind,provider_id,ref,message,created_at) VALUES(?,?,?,?,?,?,?)", (run, level, kind, prov, ref, msg, _now()))


def validate(offers: list[Offer]) -> str | None:
    if not offers:
        return "empty extraction"
    seen = set()
    for o in offers:
        if not o.model_id or o.model_id in seen:
            return f"missing or duplicate model id {o.model_id!r}"
        seen.add(o.model_id)
        for (comp, var), amt in o.prices.items():
            try:
                if Decimal(amt) < 0:
                    return f"negative price {o.model_id}/{comp}"
            except InvalidOperation:
                return f"non-decimal price {o.model_id}/{comp}"
    return None


def _price_record(a: SourceAdapter, model, comp, var, amt):
    return {"model_id": model, "component": comp, "price": {"amount": amt, "currency": a.currency, "unit": a.unit, "conditions": None},
            "meta": {"status": "official", "source_ids": [a.source_id], "checked_at": _now()}, "variant": var}


def _insert_price(db, rev, a, model, comp, var, amt):
    r = _price_record(a, model, comp, var, amt)
    db.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (a.provider_id, model, comp, "", var, amt, a.currency, a.unit, "official", _J([a.source_id]), r["meta"]["checked_at"], rev, _J(r)))
    db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,new_data) VALUES(?,?,?,?,?)", (rev, "price", f"{a.provider_id}|{model}|{comp}|{var}", "insert", _J(r)))


def _insert_model(db, rev, a, o: Offer):
    r = {"model_id": o.model_id, "context_tokens": o.context_tokens, "meta": {"status": "official", "source_ids": [a.source_id], "checked_at": _now()}}
    if o.capabilities is not None:
        r["capabilities"] = list(o.capabilities)
    db.execute("INSERT INTO model(provider_id,model_id,capabilities,context_tokens,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?)",
               (a.provider_id, o.model_id, _J(o.capabilities) if o.capabilities is not None else None, o.context_tokens, "official", _J([a.source_id]), r["meta"]["checked_at"], rev, _J(r)))
    db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,new_data) VALUES(?,?,?,?,?)", (rev, "model", f"{a.provider_id}|{o.model_id}", "insert", _J(r)))


def capability_changes(db, a, offers):
    """Only maintain official rows owned exclusively by this source."""
    caps = {o.model_id: o.capabilities for o in offers if o.capabilities is not None}
    changes = []
    for row in db.execute("SELECT * FROM v_model WHERE provider_id=? AND status='official'", (a.provider_id,)):
        mid = row["model_id"]
        if mid not in caps or json.loads(row["source_ids"]) != [a.source_id]:
            continue
        if row["capabilities"] != _J(caps[mid]):
            changes.append((dict(row), caps[mid]))
    return changes


def replace_capabilities(db, rev, changes, fetch_id):
    """Version the model without touching its prices, context, or lifecycle."""
    for old, caps in changes:
        new = dict(old)
        row_id = new.pop("row_id")
        if db.execute("UPDATE model SET rev_to=? WHERE row_id=? AND rev_to IS NULL", (rev, row_id)).rowcount != 1:
            raise ProviderDBError("model changed during capability refresh")
        record = json.loads(old["data"])
        record["capabilities"] = list(caps)
        record["meta"]["checked_at"] = _now()
        new.update(capabilities=_J(caps), checked_at=record["meta"]["checked_at"], rev_from=rev, data=_J(record))
        db.execute(f"INSERT INTO model({','.join(new)}) VALUES({','.join('?' * len(new))})", list(new.values()))
        db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,old_data,new_data,fetch_id) VALUES(?,?,?,?,?,?,?)",
                   (rev, "model", f"{old['provider_id']}|{old['model_id']}", "update", old["data"], new["data"], fetch_id))


def _apply(db, run, a: SourceAdapter, offers: list[Offer], fetch_id: int) -> tuple[str, str, int | None]:
    cur = {(r["model_id"], r["component"], r["variant"]): dict(r) for r in db.execute(
        "SELECT * FROM v_price WHERE provider_id=? AND unit=? AND quality_tier='' AND amount IS NOT NULL AND source_ids LIKE ?", (a.provider_id, a.unit, f'%"{a.source_id}"%'))}
    known_models = {r[0] for r in db.execute("SELECT model_id FROM v_model WHERE provider_id=?", (a.provider_id,))}
    updates, held, adds, new_models = [], [], [], []
    for o in offers:
        if o.model_id not in known_models:
            new_models.append(o)
            continue
        for (comp, var), amt in o.prices.items():
            row = cur.get((o.model_id, comp, var))
            if row is None:
                if not db.execute("SELECT 1 FROM v_price WHERE provider_id=? AND model_id=? AND component=? AND quality_tier='' AND variant=? AND unit=?", (a.provider_id, o.model_id, comp, var, a.unit)).fetchone():
                    adds.append((o.model_id, comp, var, amt))
                continue
            old, new = Decimal(row["amount"]), Decimal(amt)
            if old == new:
                continue
            implausible = (new > 0) if old == 0 else (new / old > UP_X or new / old < DOWN_X)
            (held if implausible else updates).append((row, amt))
    for row, amt in held:
        key = f"{a.provider_id}|{row['model_id']}|{row['component']}|{row['variant']}"
        if db.execute("SELECT 1 FROM held_change WHERE row_key=? AND state='held' AND new_data=?", (key, _J({"amount": amt, "old": row["amount"]}))).fetchone():
            continue                                    # same pending proposal: do not repeat the alarm every run
        db.execute("INSERT INTO held_change(run_id,table_name,row_key,new_data,reason) VALUES(?,?,?,?,?)", (run, "price", key, _J({"amount": amt, "old": row["amount"]}), f"implausible change {row['amount']} -> {amt}"))
        _event(db, run, "anomaly", "price_held", a.provider_id, key, f"{row['amount']} -> {amt} held for confirmation, current value unchanged")
    rev = None
    changes = capability_changes(db, a, offers)
    if updates or adds or new_models or changes:
        with open_revision(db, "hausmeister", f"{a.source_id}: {len(updates)} updated, {len(adds)} price(s) added, {len(new_models)} model(s) added, {len(changes)} capability updates") as rev:
            replace_capabilities(db, rev, changes, fetch_id)
            for row, amt in updates:
                replace_price_row(db, rev, row, amt, fetch_id)
            for m, comp, var, amt in adds:
                _insert_price(db, rev, a, m, comp, var, amt)
            for o in new_models:
                _insert_model(db, rev, a, o)
                for (comp, var), amt in o.prices.items():
                    _insert_price(db, rev, a, o.model_id, comp, var, amt)
        for row, amt in updates:
            _event(db, run, "change", "price_changed", a.provider_id, f"{row['model_id']}/{row['component']}", f"{row['amount']} -> {amt}")
        for o in new_models:
            _event(db, run, "change", "model_added", a.provider_id, o.model_id, f"new model with {len(o.prices)} price(s)")
    offered = {o.model_id for o in offers}
    gone = sorted({k[0] for k in cur} - offered)
    if gone:
        _event(db, run, "anomaly", "model_missing", a.provider_id, ",".join(gone[:5]), f"{len(gone)} model(s) no longer in source; NOT closed automatically")
    outcome = "applied" if rev else ("held" if held else "unchanged")
    return outcome, f"{len(updates)} updated, {len(adds)} added, {len(new_models)} new models, {len(held)} held, {len(gone)} missing", rev


def run_source(db: sqlite3.Connection, a: SourceAdapter, fetch: Callable | None = None, trigger: str = "schedule") -> str:
    fetch = fetch or fetch_raw
    ensure_source(db, a)
    run = db.execute("INSERT INTO update_run(started_at,trigger,provider_id,source_id,outcome) VALUES(?,?,?,?,'running')", (_now(), trigger, a.provider_id, a.source_id)).lastrowid

    def finish(outcome, detail="", fetch_id=None, rev=None):
        db.execute("UPDATE update_run SET outcome=?,detail=?,fetch_id=?,rev_id=? WHERE run_id=?", (outcome, detail, fetch_id, rev, run))
        return outcome

    h = db.execute("SELECT consecutive_failures FROM source_health WHERE provider_id=? AND source_id=?", (a.provider_id, a.source_id)).fetchone()
    try:
        raw = fetch(a.url)
    except Exception as e:  # noqa: BLE001 - any retrieval failure: keep last valid data
        n = (h[0] if h else 0) + 1
        db.execute("INSERT INTO source_health(provider_id,source_id,last_ok_at,last_try_at,consecutive_failures,stale) VALUES(?,?,NULL,?,?,1) "
                   "ON CONFLICT(provider_id,source_id) DO UPDATE SET last_try_at=excluded.last_try_at,consecutive_failures=excluded.consecutive_failures,stale=1", (a.provider_id, a.source_id, _now(), n))
        _event(db, run, "problem" if n >= 3 else "info", "source_unreachable", a.provider_id, a.source_id, f"{n}x unreachable: {e}; last valid data kept")
        return finish("unreachable", str(e))
    prev = db.execute("SELECT content_sha256 FROM source_fetch WHERE provider_id=? AND source_id=? ORDER BY fetch_id DESC LIMIT 1", (a.provider_id, a.source_id)).fetchone()
    fid = db.execute("INSERT INTO source_fetch(provider_id,source_id,retrieved_at,http_status,content_sha256,prev_sha256) VALUES(?,?,?,?,?,?)",
                     (a.provider_id, a.source_id, _now(), raw.status, raw.sha256, prev[0] if prev else None)).lastrowid
    db.execute("INSERT INTO source_health(provider_id,source_id,last_ok_at,last_try_at,consecutive_failures,stale) VALUES(?,?,?,?,0,0) "
               "ON CONFLICT(provider_id,source_id) DO UPDATE SET last_ok_at=excluded.last_ok_at,last_try_at=excluded.last_try_at,consecutive_failures=0,stale=0", (a.provider_id, a.source_id, _now(), _now()))
    # Re-evaluate the OpenRouter feed even after a parser upgrade on identical bytes.
    if prev and prev[0] == raw.sha256 and (a.provider_id, a.source_id) != ("openrouter", "or_models_api"):
        return finish("unchanged", "same content hash", fid)
    if a.extract is None:                                # T2 page: no deterministic extractor
        if not prev or prev[0] is None:
            return finish("baseline", "first raw fetch recorded", fid)
        _event(db, run, "change", "page_changed", a.provider_id, a.source_id, "page content changed; needs review (no auto-commit)")
        return finish("needs_review", "hash changed", fid)
    try:
        offers = a.extract(raw.body)
        bad = validate(offers)
    except Exception as e:  # noqa: BLE001
        offers, bad = [], f"extractor failed: {e}"
    if bad:
        _event(db, run, "problem", "invalid_data", a.provider_id, a.source_id, bad + "; last valid data kept")
        return finish("invalid", bad, fid)
    if prev and prev[0] == raw.sha256:
        changes = capability_changes(db, a, offers)
        if not changes:
            return finish("unchanged", "same content hash", fid)
        with open_revision(db, "hausmeister", f"{a.source_id}: {len(changes)} capability updates") as rev:
            replace_capabilities(db, rev, changes, fid)
        return finish("applied", "capabilities only", fid, rev)
    outcome, detail, rev = _apply(db, run, a, offers, fid)
    return finish(outcome, detail, fid, rev)


def run_due(db: sqlite3.Connection, *, fetch: Callable | None = None, now: datetime.datetime | None = None,
            adapters: dict | None = None) -> list[tuple[str, str, str]]:
    """Run every enabled source whose interval has elapsed (U02). Sources without a registered adapter are skipped."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    reg = REGISTRY if adapters is None else adapters
    out = []
    for key, a in sorted(reg.items()):
        if db.execute("SELECT 1 FROM provider WHERE provider_id=?", (a.provider_id,)).fetchone() is None:
            continue
        ensure_source(db, a)
        s = db.execute("SELECT s.interval_s,s.enabled,h.last_try_at FROM schedule s LEFT JOIN source_health h USING(provider_id,source_id) WHERE s.provider_id=? AND s.source_id=?", key).fetchone()
        if not s["enabled"]:
            continue
        last = datetime.datetime.fromisoformat(s["last_try_at"]) if s["last_try_at"] else None
        if last is None or (now - last).total_seconds() >= s["interval_s"]:
            out.append((a.provider_id, a.source_id, run_source(db, a, fetch)))
    return out

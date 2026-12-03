"""Server -> client delta sync (A04): hash-verified bundles, atomic apply, offline as the normal case."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Callable

from tollgate.providerdb.store import SCHEMA_VERSION, _now

FACT = ["access", "model", "plan", "price", "limit_rule", "usage_interface", "operations_fact"]


class SyncError(Exception):
    pass


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _rows(db: sqlite3.Connection, sql: str, args=()) -> list[dict]:
    cur = db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _digest(b: dict) -> str:
    return hashlib.sha256(canon({k: v for k, v in b.items() if k != "sha256"}).encode()).hexdigest()


def server_bundle(db: sqlite3.Connection, since: int, fetch_since: int = 0, event_since: int = 0, max_revs: int | None = None, mask: bool = True) -> dict:
    """Consistent state change from cursor `since` to `to_rev`, paged by whole revisions.

    Closures after `to_rev` are masked so a page never shows a row as closed before its closing revision arrived.
    Runs in ONE read transaction (consistent snapshot even while the Hausmeister writes).
    """
    db.execute("BEGIN")
    try:
        rev_max = db.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]
        to_rev = rev_max if not max_revs else min(rev_max, since + max_revs)
        b = {"schema": int(db.execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()[0]),
             "epoch": db.execute("SELECT v FROM schema_info WHERE k='epoch'").fetchone()[0],
             "from_rev": since, "to_rev": to_rev, "rev_max": rev_max, "tables": {}}
        T = b["tables"]
        T["revision"] = _rows(db, "SELECT * FROM revision WHERE rev_id>? AND rev_id<=?", (since, to_rev))
        T["provider"] = _rows(db, "SELECT * FROM provider WHERE rev_from>? AND rev_from<=?", (since, to_rev))
        T["source"] = _rows(db, "SELECT * FROM source WHERE rev_from>? AND rev_from<=?", (since, to_rev))
        T["change_log"] = _rows(db, "SELECT * FROM change_log WHERE rev_id>? AND rev_id<=?", (since, to_rev))
        for t in FACT:
            rs = _rows(db, f"SELECT * FROM {t} WHERE rev_from<=? AND (rev_from>? OR rev_to>?)", (to_rev, since, since))
            for r in rs:
                if mask and r["rev_to"] is not None and r["rev_to"] > to_rev:
                    r["rev_to"] = None
            T[t] = rs
        T["source_fetch"] = _rows(db, "SELECT * FROM source_fetch WHERE fetch_id>?", (fetch_since,))
        T["update_event"] = _rows(db, "SELECT * FROM update_event WHERE event_id>?", (event_since,))
    finally:
        db.execute("COMMIT")
    b["sha256"] = _digest(b)
    return b


def client_apply(db: sqlite3.Connection, b: dict, *, fail_after_table: str | None = None) -> None:
    """Verify, then apply in one transaction. The cursor advances only when everything is applied."""
    if _digest(b) != b.get("sha256"):
        raise SyncError("hash_mismatch")
    if b["schema"] > SCHEMA_VERSION:
        raise SyncError("schema_too_new: update TollGate")
    st = _rows(db, "SELECT * FROM sync_state")[0]
    if st["epoch"] not in (None, b["epoch"]):
        raise SyncError("epoch_changed: full resync required")
    if b["from_rev"] != st["rev"]:
        raise SyncError(f"not_contiguous: have {st['rev']}, bundle from {b['from_rev']}")
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("PRAGMA defer_foreign_keys=ON")        # change_log may reference a source_fetch that arrives later in the same bundle
        for t, rs in b["tables"].items():
            verb = "INSERT OR IGNORE" if t == "update_event" else "INSERT OR REPLACE"
            for r in rs:
                db.execute(f"{verb} INTO {t}({','.join(r)}) VALUES({','.join('?' * len(r))})", list(r.values()))
            if t == fail_after_table:
                raise RuntimeError("simulated crash during apply")
        mf = max([r["fetch_id"] for r in b["tables"]["source_fetch"]] or [st["fetch_id"]])
        me = max([r["event_id"] for r in b["tables"]["update_event"]] or [st["event_id"]])
        db.execute("UPDATE sync_state SET epoch=?,rev=?,fetch_id=?,event_id=?,last_ok_at=?,last_try_at=?,consecutive_failures=0,last_error=NULL WHERE id=1",
                   (b["epoch"], b["to_rev"], mf, me, _now(), _now()))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def reset_for_resync(db: sqlite3.Connection) -> None:
    """After an epoch change (server restored/rebuilt): drop replicated data, keep local state; next sync is a full snapshot."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for t in ("change_log", "update_event", "source_fetch", *FACT, "source", "provider", "revision"):
            db.execute(f"DELETE FROM {t}")
        db.execute("UPDATE sync_state SET epoch=NULL,rev=0,fetch_id=0,event_id=0 WHERE id=1")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def client_sync(client: sqlite3.Connection, fetch: Callable[[int, int, int, int | None], dict], page_revs: int | None = None) -> str:
    """One sync run (pages until caught up). Any failure keeps the local copy usable and records the error."""
    try:
        while True:
            st = _rows(client, "SELECT * FROM sync_state")[0]
            b = fetch(st["rev"], st["fetch_id"], st["event_id"], page_revs)
            client_apply(client, b)
            if b["to_rev"] >= b["rev_max"]:
                return "ok"
    except Exception as e:  # noqa: BLE001 - offline/corrupt/etc.: record, never raise into the caller
        reason = str(e)
        client.execute("BEGIN IMMEDIATE")
        client.execute("UPDATE sync_state SET last_try_at=?,consecutive_failures=consecutive_failures+1,last_error=? WHERE id=1", (_now(), reason))
        client.execute("COMMIT")
        return f"failed: {reason}"

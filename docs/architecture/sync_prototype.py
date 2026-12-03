#!/usr/bin/env python3
"""A04 prototype: server -> client delta sync with offline operation and failure handling (no network).
Run from repo root: python3 docs/architecture/sync_prototype.py"""
import hashlib, json, sqlite3, sys
sys.path.insert(0, "docs/architecture")
import provider_db_prototype as A01

SUPPORTED_SCHEMA = 1
FACT = ["access", "model", "plan", "price", "limit_rule", "usage_interface", "operations_fact"]     # PK row_id, rev_from/rev_to
TABLES_PK = {"provider": "provider_id", "source": "provider_id,source_id", "revision": "rev_id", "change_log": "change_id",
             "source_fetch": "fetch_id", "update_event": "event_id", **{t: "row_id" for t in FACT}}

def canon(o): return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def rows(db, sql, args=()):
    cur = db.execute(sql, args); cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]

# ------------------------------------------------------------------ server side
def server_bundle(db, since, fetch_since=0, event_since=0, max_revs=None, mask=True):
    """Consistent state change from cursor `since` up to `to_rev` (paged by whole revisions)."""
    rev_max = db.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]
    to_rev = rev_max if not max_revs else min(rev_max, since + max_revs)
    b = {"schema": int(db.execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()[0]),
         "epoch": db.execute("SELECT v FROM schema_info WHERE k='epoch'").fetchone()[0],
         "from_rev": since, "to_rev": to_rev, "rev_max": rev_max, "tables": {}}
    T = b["tables"]
    T["revision"] = rows(db, "SELECT * FROM revision WHERE rev_id>? AND rev_id<=?", (since, to_rev))
    T["provider"] = rows(db, "SELECT * FROM provider WHERE rev_from>? AND rev_from<=?", (since, to_rev))
    T["source"] = rows(db, "SELECT * FROM source WHERE rev_from>? AND rev_from<=?", (since, to_rev))
    T["change_log"] = rows(db, "SELECT * FROM change_log WHERE rev_id>? AND rev_id<=?", (since, to_rev))
    for t in FACT:                      # rows opened or closed in range; closures after to_rev are MASKED (state as of to_rev)
        rs = rows(db, f"SELECT * FROM {t} WHERE rev_from<=? AND (rev_from>? OR rev_to>?)", (to_rev, since, since))
        for r in rs:
            if mask and r["rev_to"] is not None and r["rev_to"] > to_rev: r["rev_to"] = None
        T[t] = rs
    T["source_fetch"] = rows(db, "SELECT * FROM source_fetch WHERE fetch_id>?", (fetch_since,))
    T["update_event"] = rows(db, "SELECT * FROM update_event WHERE event_id>?", (event_since,)) if _has(db, "update_event") else []
    b["sha256"] = hashlib.sha256(canon({k: v for k, v in b.items() if k != "sha256"}).encode()).hexdigest()
    return b

def _has(db, t): return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone() is not None

# ------------------------------------------------------------------ client side
class SyncError(Exception): pass

def client_apply(db, b, fail_after_table=None):
    """Verify, then apply atomically. Cursor advances only when everything is applied."""
    h = hashlib.sha256(canon({k: v for k, v in b.items() if k != "sha256"}).encode()).hexdigest()
    if h != b.get("sha256"): raise SyncError("hash_mismatch")
    if b["schema"] > SUPPORTED_SCHEMA: raise SyncError("schema_too_new: update TollGate")
    st = rows(db, "SELECT * FROM sync_state")[0]
    if st["epoch"] not in (None, b["epoch"]): raise SyncError("epoch_changed: full resync required")
    if b["from_rev"] != st["rev"]: raise SyncError(f"not_contiguous: have {st['rev']}, bundle from {b['from_rev']}")
    with db:                                           # one transaction
        for t, rs in b["tables"].items():
            verb = "INSERT OR IGNORE" if t == "update_event" else "INSERT OR REPLACE"   # events are immutable on the server
            for r in rs:
                db.execute(f"{verb} INTO {t}({','.join(r)}) VALUES({','.join('?'*len(r))})", list(r.values()))
            if t == fail_after_table: raise RuntimeError("simulated crash during apply")
        mf = max([r["fetch_id"] for r in b["tables"]["source_fetch"]] or [st["fetch_id"]])
        me = max([r["event_id"] for r in b["tables"]["update_event"]] or [st["event_id"]])
        db.execute("UPDATE sync_state SET epoch=?,rev=?,fetch_id=?,event_id=?,last_ok_at=?,last_try_at=?,consecutive_failures=0,last_error=NULL WHERE id=1",
                   (b["epoch"], b["to_rev"], mf, me, A01.now(), A01.now()))

def client_sync(client, server_fn, page_revs=None):
    """One sync run: pages until caught up. Any failure keeps the local copy usable and records the error."""
    try:
        while True:
            st = rows(client, "SELECT * FROM sync_state")[0]
            b = server_fn(st["rev"], st["fetch_id"], st["event_id"], page_revs)
            client_apply(client, b)
            if b["to_rev"] >= b["rev_max"]: return "ok"
    except Exception as e:
        reason = str(e)
        with client:
            client.execute("UPDATE sync_state SET last_try_at=?,consecutive_failures=consecutive_failures+1,last_error=? WHERE id=1", (A01.now(), reason))
        return f"failed: {reason}"

# ------------------------------------------------------------------ test
def fingerprint(db):                      # current provider data as the client would read it
    out = {}
    for t in FACT: out[t] = sorted(canon(r) for r in rows(db, f"SELECT * FROM {t} WHERE rev_to IS NULL"))
    out["sources"] = sorted(canon(r) for r in rows(db, "SELECT provider_id,source_id,url FROM source"))
    return hashlib.sha256(canon(out).encode()).hexdigest()

def new_client():
    c = sqlite3.connect(":memory:"); c.executescript(open("src/tollgate/providerdb/sql/provider-db-v1.sql").read())
    c.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-ops.sql").read()); c.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-sync.sql").read()); return c

if __name__ == "__main__":
    srv = sqlite3.connect(":memory:"); srv.execute("PRAGMA foreign_keys=ON"); A01.load(srv)
    srv.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-ops.sql").read())
    srv.execute("INSERT INTO schema_info VALUES('epoch','epoch-A')"); srv.commit()
    online = lambda s, f, e, p: server_bundle(srv, s, f, e, p)
    ok = {}
    c = new_client()
    ok["1 initial snapshot"] = client_sync(c, online) == "ok" and fingerprint(c) == fingerprint(srv)
    p = srv.execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND amount IS NOT NULL AND component='input' ORDER BY row_id LIMIT 3").fetchall()
    for i, (pid, m, comp) in enumerate(p): A01.update_price(srv, pid, m, comp, str(100 + i), reason=f"test change {i}")
    srv.execute("INSERT INTO update_event(level,kind,provider_id,message,created_at) VALUES('change','price_changed','x','t',?)", (A01.now(),)); srv.commit()
    def offline(*a): raise ConnectionError("no network")
    before = fingerprint(c)
    r = client_sync(c, offline)
    ok["2 offline: copy stays readable, error recorded"] = r.startswith("failed") and fingerprint(c) == before and rows(c, "SELECT * FROM sync_state")[0]["consecutive_failures"] == 1
    def corrupt(s, f, e, pg): b = server_bundle(srv, s, f, e, pg); b["tables"]["price"][0]["amount"] = "0.0001"; return b
    ok["3 corrupted bundle rejected, nothing applied"] = "hash_mismatch" in client_sync(c, corrupt) and fingerprint(c) == before
    def crash_apply(client, srv_fn):
        b = srv_fn(rows(client, "SELECT rev FROM sync_state")[0]["rev"], 0, 0, None)
        try: client_apply(client, b, fail_after_table="price")
        except RuntimeError: return True
    ok["4 crash mid-apply rolls back"] = crash_apply(c, online) and fingerprint(c) == before and rows(c, "SELECT rev FROM sync_state")[0]["rev"] == 1
    ok["5 delta paged by revision (1 per page)"] = client_sync(c, online, page_revs=1) == "ok" and fingerprint(c) == fingerprint(srv) and rows(c, "SELECT rev FROM sync_state")[0]["rev"] == 4
    ok["6 repeat sync is idempotent"] = client_sync(c, online) == "ok" and fingerprint(c) == fingerprint(srv) and rows(c, "SELECT consecutive_failures FROM sync_state")[0]["consecutive_failures"] == 0
    ok["7 events replicated"] = c.execute("SELECT COUNT(*) FROM update_event").fetchone()[0] == srv.execute("SELECT COUNT(*) FROM update_event").fetchone()[0] == 1
    # mid-page consistency: stop after revision 2 of 4. The row closed by revision 3 must still be OPEN on the client (never vanish),
    # the row closed by revision 2 must be closed and its replacement open. (Rows addressed by row_id: a model can have several open price tiers.)
    r3 = srv.execute("SELECT row_id FROM price WHERE rev_to=3").fetchone()[0]
    r2 = srv.execute("SELECT row_id FROM price WHERE rev_to=2").fetchone()[0]
    def page_state(mask):
        cc = new_client(); client_apply(cc, server_bundle(srv, 0, 0, 0, 2, mask=mask))
        g = lambda rid: cc.execute("SELECT rev_to FROM price WHERE row_id=?", (rid,)).fetchone()[0]
        return g(r3), g(r2), cc.execute("SELECT COUNT(*) FROM price WHERE rev_from=3").fetchone()[0]
    s3, s2, future_rows = page_state(True)
    ok["8 page boundary: pending closure masked, applied closure visible, no future rows"] = s3 is None and s2 == 2 and future_rows == 0
    ok["8b mutation check: without masking the pending row is closed early (test is sensitive)"] = page_state(False)[0] == 3
    # server restored from older backup -> epoch changes, client must resync fully
    srv2 = sqlite3.connect(":memory:"); A01.load(srv2); srv2.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-ops.sql").read())
    srv2.execute("INSERT INTO schema_info VALUES('epoch','epoch-B')"); srv2.commit()
    restored = lambda s, f, e, pg: server_bundle(srv2, s, f, e, pg)
    r = client_sync(c, restored); ok["9 restored server detected (epoch)"] = "epoch_changed" in r
    c_new = new_client(); ok["10 full resync after restore"] = client_sync(c_new, restored) == "ok" and fingerprint(c_new) == fingerprint(srv2)
    newer = lambda s, f, e, pg: {**server_bundle(srv, s, f, e, pg), "schema": 2}
    # re-hash so only the schema check can reject
    def newer_fn(s, f, e, pg):
        b = server_bundle(srv, s, f, e, pg); b["schema"] = 2; b.pop("sha256")
        b["sha256"] = hashlib.sha256(canon(b).encode()).hexdigest(); return b
    c4 = new_client(); ok["11 newer server schema refused"] = "schema_too_new" in client_sync(c4, newer_fn) and c4.execute("SELECT COUNT(*) FROM price").fetchone()[0] == 0
    for k, v in ok.items(): print(f"{k:50s} {'OK' if v else 'FAIL'}")
    size = len(canon(server_bundle(srv, 0, 0, 0, None)))
    print(f"full snapshot {size/1e6:.2f} MB json; delta for 3 changes {len(canon(server_bundle(srv, 1, 0, 0, None)))/1e3:.1f} KB")
    sys.exit(0 if all(ok.values()) else 1)

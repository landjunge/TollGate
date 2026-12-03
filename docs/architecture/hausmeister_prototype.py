#!/usr/bin/env python3
"""A03 prototype: deterministic Hausmeister pipeline core (no AI agent, no network in the test).
fetch -> hash -> unchanged? -> extract -> validate -> diff -> plausibility -> apply (one revision) | hold | invalid | unreachable.
Run from repo root: python3 docs/architecture/hausmeister_prototype.py"""
import hashlib, json, sqlite3, sys
from decimal import Decimal, InvalidOperation
sys.path.insert(0, "docs/architecture")
import provider_db_prototype as A01

UP_X, DOWN_X = Decimal(3), Decimal("0.5")        # implausible: > +300 % or < -50 %  -> hold for confirmation (data quality gate)

def ev(db, run, level, kind, prov, ref, msg):
    db.execute("INSERT INTO update_event(run_id,level,kind,provider_id,ref,message,created_at) VALUES(?,?,?,?,?,?,?)", (run, level, kind, prov, ref, msg, A01.now()))

# ---- T1 extractor: OpenRouter-style models directory (deterministic, no LLM) -> {(model, component): amount per 1M tokens}
def extract_openrouter(raw: bytes):
    out = {}
    for m in json.loads(raw)["data"]:
        for comp, key in (("input", "prompt"), ("output", "completion")):
            v = (m.get("pricing") or {}).get(key)
            if v is None: continue
            out[(m["id"], comp)] = format(Decimal(str(v)) * 1_000_000, "f").rstrip("0").rstrip(".") or "0"
    return out

def validate(prices):
    for (model, comp), amt in prices.items():
        try:
            if Decimal(amt) < 0: return f"negative price {model}/{comp}"
        except InvalidOperation: return f"non-decimal price {model}/{comp}"
    return None if prices else "empty extraction"

def run_source(db, provider, source, fetch_fn, extractor, trigger="schedule"):
    run = db.execute("INSERT INTO update_run(started_at,trigger,provider_id,source_id,outcome) VALUES(?,?,?,?,'?')", (A01.now(), trigger, provider, source)).lastrowid
    def finish(outcome, detail="", fetch_id=None, rev=None):
        db.execute("UPDATE update_run SET outcome=?,detail=?,fetch_id=?,rev_id=? WHERE run_id=?", (outcome, detail, fetch_id, rev, run)); db.commit(); return outcome
    h = db.execute("SELECT consecutive_failures FROM source_health WHERE provider_id=? AND source_id=?", (provider, source)).fetchone()
    try:
        raw = fetch_fn()
    except Exception as e:                                  # source down: keep last valid data, never delete
        n = (h[0] if h else 0) + 1
        db.execute("INSERT INTO source_health VALUES(?,?,NULL,?,?,?) ON CONFLICT(provider_id,source_id) DO UPDATE SET last_try_at=excluded.last_try_at,consecutive_failures=excluded.consecutive_failures,stale=excluded.stale",
                   (provider, source, A01.now(), n, int(n >= 1)))
        ev(db, run, "problem" if n >= 3 else "info", "source_unreachable", provider, source, f"{n}x unreachable: {e}; last valid data kept")
        return finish("unreachable", str(e))
    sha = hashlib.sha256(raw).hexdigest()
    prev = db.execute("SELECT content_sha256 FROM source_fetch WHERE provider_id=? AND source_id=? ORDER BY fetch_id DESC LIMIT 1", (provider, source)).fetchone()
    fid = db.execute("INSERT INTO source_fetch(provider_id,source_id,retrieved_at,http_status,content_sha256,prev_sha256) VALUES(?,?,?,?,?,?)",
                     (provider, source, A01.now(), 200, sha, prev[0] if prev else None)).lastrowid
    db.execute("INSERT INTO source_health VALUES(?,?,?,?,0,0) ON CONFLICT(provider_id,source_id) DO UPDATE SET last_ok_at=excluded.last_ok_at,last_try_at=excluded.last_try_at,consecutive_failures=0,stale=0", (provider, source, A01.now(), A01.now()))
    if prev and prev[0] == sha:
        return finish("unchanged", fetch_id=fid)
    if extractor is None:                                   # T2 page: change detected, no deterministic extractor -> human/assisted review
        ev(db, run, "change", "page_changed", provider, source, "page content changed; needs review (no auto-commit)")
        return finish("needs_review", fetch_id=fid)
    try:
        new = extractor(raw); bad = validate(new)
    except Exception as e:
        new, bad = {}, f"extractor failed: {e}"
    if bad:
        ev(db, run, "problem", "invalid_data", provider, source, bad + "; last valid data kept")
        return finish("invalid", bad, fid)
    cur = {(r[0], r[1]): (r[2], r[3]) for r in db.execute("SELECT model_id,component,amount,row_id FROM price WHERE provider_id=? AND quality_tier='' AND variant='' AND rev_to IS NULL AND status='official' AND amount IS NOT NULL", (provider,))}   # base rows (variant '') only: variants belong to dedicated extractors
    changes, held = [], []
    for k, amt in new.items():
        if k not in cur or Decimal(cur[k][0]) == Decimal(amt): continue
        old = Decimal(cur[k][0]); ratio = (Decimal(amt) / old) if old else None
        (held if ratio is not None and (ratio > UP_X or ratio < DOWN_X) else changes).append((k, amt, cur[k][0]))
    for (m, c), amt, old in held:
        db.execute("INSERT INTO held_change(run_id,table_name,row_key,new_data,reason) VALUES(?,?,?,?,?)", (run, "price", f"{provider}|{m}|{c}|", json.dumps({"amount": amt, "old": old}), f"implausible change {old} -> {amt}"))
        ev(db, run, "anomaly", "price_held", provider, f"{m}/{c}", f"{old} -> {amt} held for confirmation, current value unchanged")
    rev = None
    for (m, c), amt, old in changes:
        rev = A01.update_price(db, provider, m, c, amt, reason=f"{source} changed", fetch_id=fid)
        ev(db, run, "change", "price_changed", provider, f"{m}/{c}", f"{old} -> {amt}")
    for m in sorted({k[0] for k in new} - {k[0] for k in cur}):
        ev(db, run, "change", "model_seen", provider, m, "new model in source (add via review/adapter)")
    gone = sorted({k[0] for k in cur} - {k[0] for k in new})
    if gone: ev(db, run, "anomaly", "model_missing", provider, ",".join(gone[:5]), f"{len(gone)} model(s) no longer in source; NOT closed automatically")
    return finish("applied" if changes else ("held" if held else "unchanged"), f"{len(changes)} applied, {len(held)} held", fid, rev)

if __name__ == "__main__":
    db = sqlite3.connect(":memory:"); db.execute("PRAGMA foreign_keys=ON"); A01.load(db)
    db.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-ops.sql").read())
    P, S = "openrouter", db.execute("SELECT source_id FROM source WHERE provider_id='openrouter' LIMIT 1").fetchone()[0]
    rows = db.execute("SELECT model_id,component,amount FROM price WHERE provider_id=? AND component IN('input','output') AND status='official' AND amount IS NOT NULL AND quality_tier=''", (P,)).fetchall()
    def feed(mod=lambda d: d):                     # source mirrors the CURRENT accepted state, then mod() applies the scenario
        data = {}
        cur = db.execute("SELECT model_id,component,amount FROM price WHERE provider_id=? AND component IN('input','output') AND status='official' AND amount IS NOT NULL AND quality_tier='' AND variant='' AND rev_to IS NULL", (P,)).fetchall()
        for m, c, a in cur: data.setdefault(m, {})["prompt" if c == "input" else "completion"] = str(Decimal(a) / 1_000_000)
        d = [{"id": m, "pricing": p} for m, p in data.items()]
        return json.dumps({"data": mod(d)}).encode()
    res = {}
    res["1 first fetch (baseline hash)"] = run_source(db, P, S, lambda: feed(), extract_openrouter)         # no prior hash -> compares values: equal
    res["2 same content"] = run_source(db, P, S, lambda: feed(), extract_openrouter)
    def change(d): d[0]["pricing"]["prompt"] = str(Decimal(d[0]["pricing"]["prompt"]) * Decimal("1.5")); return d
    res["3 +50% price (plausible)"] = run_source(db, P, S, lambda: feed(change), extract_openrouter)
    def spike(d): d[1]["pricing"]["completion"] = str(Decimal(d[1]["pricing"]["completion"]) * 20); return d
    res["4 x20 price (implausible)"] = run_source(db, P, S, lambda: feed(spike), extract_openrouter)
    def neg(d): d[2]["pricing"]["prompt"] = "-1"; return d
    res["5 negative price (invalid)"] = run_source(db, P, S, lambda: feed(neg), extract_openrouter)
    def down(): raise ConnectionError("HTTP 503")
    res["6 source down"] = run_source(db, P, S, down, extract_openrouter)
    db.execute("INSERT INTO source(source_id,provider_id,url,kind,update_mechanism) VALUES(?,?,?,?,?)", (S + "-page", P, "https://example.invalid/pricing", "official_page", "HTML page; hash + diff only"))
    stale_after_outage = db.execute("SELECT stale,consecutive_failures FROM source_health WHERE source_id=?", (S,)).fetchone()
    res["7 page without extractor"] = run_source(db, P, S + "-page", lambda: b"<html>new</html>", None)
    res["8 model removed"] = run_source(db, P, S, lambda: feed(lambda d: d[:-1]), extract_openrouter)
    exp = {"1":"unchanged","2":"unchanged","3":"applied","4":"held","5":"invalid","6":"unreachable","7":"needs_review","8":"unchanged"}
    bad = [k for k, v in res.items() if exp[k[0]] != v]
    for k, v in res.items(): print(f"{k:34s} -> {v}")
    revs = db.execute("SELECT COUNT(*) FROM revision").fetchone()[0]
    print("revisions:", revs, "(1 import + 1 applied)  held:", db.execute("SELECT COUNT(*) FROM held_change").fetchone()[0],
          " events:", dict(db.execute("SELECT kind,COUNT(*) FROM update_event GROUP BY kind").fetchall()))
    print("stale flag right after outage (stale, failures):", stale_after_outage)
    hk = db.execute("SELECT row_key,new_data FROM held_change").fetchone()
    _, hm, hc, _ = hk[0].split("|"); old = json.loads(hk[1])["old"]
    now_amt = db.execute("SELECT amount FROM v_price WHERE provider_id=? AND model_id=? AND component=?", (P, hm, hc)).fetchone()[0]
    held_ok = Decimal(now_amt) == Decimal(old)
    print("held price still at old value in current data:", held_ok, f"({now_amt})")
    print("FAILED:", bad or "none")
    sys.exit(1 if bad or revs != 2 or stale_after_outage != (1, 1) or not held_ok else 0)

"""S03: import the researched provider dataset (docs/research/providers/*.json) into the provider DB.

One import = one revision. Unknown values stay NULL/'unknown' (never estimated). Re-running with identical
data changes nothing. Later changes are the Hausmeister's job (A03), not a second import.
"""
from __future__ import annotations

import glob
import json
import re
import sqlite3
from pathlib import Path

from tollgate.providerdb.store import ProviderDBError, open_revision

TABLE_FOR = {"access": "access", "models": "model", "plans": "plan", "prices": "price", "limits": "limit_rule",
             "usage_interfaces": "usage_interface"}
_J = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)  # noqa: E731


def _meta(r):
    m = r.get("meta") or {}
    return m.get("status", "unknown"), _J(m.get("source_ids", [])), m.get("checked_at")


def load_files(src: str | Path) -> list[dict]:
    files = sorted(glob.glob(str(Path(src) / "*.json")))
    if not files:
        raise ProviderDBError(f"no provider files in {src}")
    out = [json.loads(Path(f).read_text(encoding="utf-8")) for f in files]
    ids = [d.get("provider_id") for d in out]
    if len(set(ids)) != len(ids) or not all(ids):
        raise ProviderDBError("provider_id missing or duplicated")
    return out


def validate(records: list[dict]) -> list[str]:
    """Structural checks that must hold before anything is written. Full JSON-Schema check: qc_providers.py."""
    bad = []
    for d in records:
        p = d.get("provider_id")
        known = {s["id"] for s in d.get("sources", [])}
        for key in TABLE_FOR:
            for r in d.get(key, []):
                m = r.get("meta") or {}
                if m.get("status") not in ("official", "measured", "derived", "unknown"):
                    bad.append(f"{p}.{key}: bad status {m.get('status')!r}")
                for s in m.get("source_ids", []):
                    if s not in known:
                        bad.append(f"{p}.{key}: dangling source {s}")
                if m.get("status") != "unknown" and not m.get("source_ids"):
                    bad.append(f"{p}.{key}: known fact without source")
        for r in d.get("prices", []):
            amt = (r.get("price") or {}).get("amount")
            if (amt is None) != ((r.get("meta") or {}).get("status") == "unknown"):
                bad.append(f"{p}.prices: amount/status mismatch for {r.get('model_id')}/{r.get('component')}")
    return bad


def _variants(prices: list[dict]) -> list[str]:
    """Schema v1.1 records carry `variant` explicitly. Records without it (v1) fall back to a value derived from the
    conditions text on key collision."""
    if prices and all("variant" in r for r in prices):
        return [r["variant"] or "" for r in prices]
    key = lambda r: (r["model_id"], r["component"], r.get("quality_tier") or "", r["price"].get("unit"))  # noqa: E731
    seen: dict = {}
    for r in prices:
        seen[key(r)] = seen.get(key(r), 0) + 1
    used: dict = {}
    out = []
    for r in prices:
        k, pr = key(r), r["price"]
        v = "" if seen[k] == 1 or not (pr.get("conditions") or "").strip() else re.sub(r"[^a-z0-9]+", "-", pr["conditions"].lower()).strip("-")[:40]
        used[(k, v)] = used.get((k, v), 0) + 1
        out.append(v + (f"-{used[(k, v)]}" if used[(k, v)] > 1 else ""))
    return out


def import_dataset(db: sqlite3.Connection, records: list[dict], *, actor: str = "import", reason: str = "initial import of provider dataset") -> int | None:
    bad = validate(records)
    if bad:
        raise ProviderDBError("dataset invalid: " + "; ".join(bad[:5]) + (f" (+{len(bad) - 5} more)" if len(bad) > 5 else ""))
    if db.execute("SELECT COUNT(*) FROM provider").fetchone()[0]:
        if fingerprint_source(records) == fingerprint_db(db):
            return None                                   # identical: nothing to do
        raise ProviderDBError("database already holds different provider data; changes go through the Hausmeister")
    with open_revision(db, actor, reason) as rev:
        for d in records:
            p = d["provider_id"]
            db.execute("INSERT INTO provider VALUES(?,?,?)", (p, "mixed", rev))
            for s in d["sources"]:
                db.execute("INSERT INTO source(source_id,provider_id,url,kind,update_mechanism,rev_from) VALUES(?,?,?,?,?,?)", (s["id"], p, s["url"], s["kind"], s.get("update_mechanism"), rev))
                db.execute("INSERT INTO source_fetch(provider_id,source_id,retrieved_at,content_sha256) VALUES(?,?,?,?)", (p, s["id"], s["retrieved_at"], s.get("content_sha256")))
            c = lambda r: (*_meta(r), rev, _J(r))  # noqa: E731
            for r in d["access"]:
                db.execute("INSERT INTO access(provider_id,kind,name,auth,automation_terms,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?)", (p, r["kind"], r.get("name"), r["auth"], r.get("automation_terms"), *c(r)))
            for r in d["models"]:
                lc = r.get("lifecycle") or {}
                db.execute("INSERT INTO model(provider_id,model_id,capabilities,context_tokens,max_output_tokens,lifecycle_state,retire_on,successor,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (p, r["model_id"], _J(r.get("capabilities")), r.get("context_tokens"), r.get("max_output_tokens"), lc.get("state"), lc.get("retire_on"), lc.get("successor"), *c(r)))
            for r in d["plans"]:
                pr = r.get("price") or {}
                db.execute("INSERT INTO plan(provider_id,plan_id,price_amount,currency,price_unit,included,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (p, r["plan_id"], pr.get("amount"), pr.get("currency"), pr.get("unit"), r.get("included"), *c(r)))
            for r, variant in zip(d["prices"], _variants(d["prices"])):
                pr = r["price"]
                db.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,conditions,min_topup,credit_expiry,tax_note,discounts,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (p, r["model_id"], r["component"], r.get("quality_tier") or "", variant, pr.get("amount"), pr.get("currency"), pr.get("unit"), pr.get("conditions"), r.get("min_topup"), r.get("credit_expiry"), r.get("tax_note"), r.get("discounts"), *c(r)))
            for r in d["limits"]:
                db.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,hard_budget_support,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (p, r["scope"], r.get("scope_id") or "", r["metric"], r.get("window"), r.get("value"), r.get("reset_rule"), r.get("hard_budget_support"), *c(r)))
            for r in d["usage_interfaces"]:
                db.execute("INSERT INTO usage_interface(provider_id,kind,endpoint,freshness,reliability,own_measurement_needed,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (p, r["kind"], r.get("endpoint"), r.get("freshness"), r.get("reliability"), int(bool(r.get("own_measurement_needed"))), *c(r)))
            ops = d.get("operations") or {}
            if ops.get("privacy"):
                db.execute("INSERT INTO operations_fact(provider_id,topic,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?)", (p, "privacy", *c(ops["privacy"])))
            for r in ops.get("measured") or []:
                db.execute("INSERT INTO operations_fact(provider_id,topic,model_id,task_class,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?)", (p, "measured", r.get("model_id"), r.get("task_class"), "measured", "[]", None, rev, _J(r)))
        db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,new_data) VALUES(?,?,?,?,?)", (rev, "*", "initial-import", "insert", _J({"providers": [d["provider_id"] for d in records]})))
    return rev


def expected_counts(records: list[dict]) -> dict[str, int]:
    n = {t: 0 for t in ("provider", "source", "access", "model", "plan", "price", "limit_rule", "usage_interface", "operations_fact")}
    for d in records:
        n["provider"] += 1
        n["source"] += len(d["sources"])
        for key, table in TABLE_FOR.items():
            n[table] += len(d.get(key, []))
        ops = d.get("operations") or {}
        n["operations_fact"] += (1 if ops.get("privacy") else 0) + len(ops.get("measured") or [])
    return n


def actual_counts(db: sqlite3.Connection) -> dict[str, int]:
    return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in expected_counts([]) if t}


def _digest(items: list[str]) -> str:
    import hashlib
    return hashlib.sha256("\n".join(sorted(items)).encode()).hexdigest()


def fingerprint_source(records: list[dict]) -> dict:
    """Counts + content hash of every record (not only counts: a changed price must differ)."""
    items = []
    for d in records:
        items += [f"provider|{d['provider_id']}"] + [f"source|{d['provider_id']}|{s['id']}|{s['url']}|{s.get('content_sha256')}" for s in d["sources"]]
        for key, table in TABLE_FOR.items():
            items += [f"{table}|{d['provider_id']}|{_J(r)}" for r in d.get(key, [])]
        ops = d.get("operations") or {}
        if ops.get("privacy"):
            items.append(f"operations_fact|{d['provider_id']}|{_J(ops['privacy'])}")
        items += [f"operations_fact|{d['provider_id']}|{_J(r)}" for r in ops.get("measured") or []]
    return {"counts": expected_counts(records), "content": _digest(items),
            "unknown": sum(1 for d in records for k in TABLE_FOR for r in d.get(k, []) if (r.get("meta") or {}).get("status") == "unknown")}


def fingerprint_db(db: sqlite3.Connection) -> dict:
    items = [f"provider|{r[0]}" for r in db.execute("SELECT provider_id FROM provider")]
    items += [f"source|{r[0]}|{r[1]}|{r[2]}|{r[3]}" for r in db.execute("SELECT s.provider_id,s.source_id,s.url,f.content_sha256 FROM source s LEFT JOIN source_fetch f USING(provider_id,source_id)")]
    for t in list(TABLE_FOR.values()) + ["operations_fact"]:
        items += [f"{t}|{r[0]}|{r[1]}" for r in db.execute(f"SELECT provider_id,data FROM {t}")]
    return {"counts": actual_counts(db), "content": _digest(items),
            "unknown": sum(db.execute(f"SELECT COUNT(*) FROM {t} WHERE status='unknown'").fetchone()[0] for t in TABLE_FOR.values())}


def verify(db: sqlite3.Connection, records: list[dict]) -> list[str]:
    """Post-import acceptance: counts equal source, unknown stays unknown, no FK errors, every fact has valid status."""
    bad = []
    if fingerprint_source(records) != fingerprint_db(db):
        bad.append(f"count/unknown mismatch: source {fingerprint_source(records)} vs db {fingerprint_db(db)}")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        bad.append("foreign key errors")
    for t in TABLE_FOR.values():
        n = db.execute(f"SELECT COUNT(*) FROM {t} WHERE rev_to IS NOT NULL").fetchone()[0]
        if n:
            bad.append(f"{t}: {n} closed rows after initial import")
    return bad


if __name__ == "__main__":  # python -m tollgate.providerdb.importer <dataset_dir> <db_path>
    import sys

    from tollgate.providerdb.store import connect
    recs = load_files(sys.argv[1])
    d = connect(sys.argv[2], server=True)
    rev = import_dataset(d, recs)
    problems = verify(d, recs)
    print("revision:", rev, "counts:", actual_counts(d), "problems:", problems or "none")
    sys.exit(1 if problems else 0)

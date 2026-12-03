#!/usr/bin/env python3
"""A01 prototype: load docs/research/providers/*.json into provider-db-v1.sql and exercise
versioning + delta feed. Run from repo root: python3 docs/architecture/provider_db_prototype.py"""
import glob, json, re, sqlite3, datetime

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def J(x): return json.dumps(x, ensure_ascii=False, sort_keys=True)
def meta(r):
    m = r.get("meta") or {}
    return m.get("status", "unknown"), J(m.get("source_ids", [])), m.get("checked_at")

def load(db, root="docs/research/providers/*.json"):
    db.executescript(open("src/tollgate/providerdb/sql/provider-db-v1.sql").read())
    db.execute("INSERT INTO schema_info VALUES('schema_version','1'),('record_schema','tollgate-provider-data-v1')")
    db.execute("INSERT INTO revision VALUES(1,?,'import','initial import of R06 dataset',NULL)", (now(),))
    for f in sorted(glob.glob(root)):
        d = json.load(open(f)); p = d["provider_id"]
        db.execute("INSERT INTO provider VALUES(?,?,1)", (p, "mixed"))
        for s in d["sources"]:
            db.execute("INSERT INTO source(source_id,provider_id,url,kind,update_mechanism) VALUES(?,?,?,?,?)", (s["id"], p, s["url"], s["kind"], s.get("update_mechanism")))
            db.execute("INSERT INTO source_fetch(provider_id,source_id,retrieved_at,content_sha256) VALUES(?,?,?,?)",
                       (p, s["id"], s["retrieved_at"], s.get("content_sha256")))
        c = lambda r: (*meta(r), 1, J(r))
        for r in d["access"]:
            db.execute("INSERT INTO access(provider_id,kind,name,auth,automation_terms,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (p, r["kind"], r.get("name"), r["auth"], r.get("automation_terms"), *c(r)))
        for r in d["models"]:
            lc = r.get("lifecycle") or {}
            db.execute("INSERT INTO model(provider_id,model_id,capabilities,context_tokens,max_output_tokens,lifecycle_state,retire_on,successor,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (p, r["model_id"], J(r.get("capabilities")), r.get("context_tokens"), r.get("max_output_tokens"), lc.get("state"), lc.get("retire_on"), lc.get("successor"), *c(r)))
        for r in d["plans"]:
            pr = r.get("price") or {}
            db.execute("INSERT INTO plan(provider_id,plan_id,price_amount,currency,price_unit,included,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (p, r["plan_id"], pr.get("amount"), pr.get("currency"), pr.get("unit"), r.get("included"), *c(r)))
        seen = {}
        for r in d["prices"]:
            k = (r["model_id"], r["component"], r.get("quality_tier") or "", r["price"].get("unit"))
            seen[k] = seen.get(k, 0) + 1
        used = {}
        for r in d["prices"]:
            pr = r["price"]
            k = (r["model_id"], r["component"], r.get("quality_tier") or "", pr.get("unit"))
            # v1.1 stand-in: variant is explicit in future records; here derived deterministically from the conditions text only on collision
            variant = "" if seen[k] == 1 or not (pr.get("conditions") or "").strip() else re.sub(r"[^a-z0-9]+", "-", pr["conditions"].lower()).strip("-")[:40]
            used[(k, variant)] = used.get((k, variant), 0) + 1
            if used[(k, variant)] > 1: variant += f"-{used[(k, variant)]}"
            db.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,conditions,min_topup,credit_expiry,tax_note,discounts,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (p, r["model_id"], r["component"], r.get("quality_tier") or "", variant, pr.get("amount"), pr.get("currency"), pr.get("unit"), pr.get("conditions"), r.get("min_topup"), r.get("credit_expiry"), r.get("tax_note"), r.get("discounts"), *c(r)))
        for r in d["limits"]:
            db.execute("INSERT INTO limit_rule(provider_id,scope,scope_id,metric,win,value,reset_rule,hard_budget_support,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (p, r["scope"], r.get("scope_id") or "", r["metric"], r.get("window"), r.get("value"), r.get("reset_rule"), r.get("hard_budget_support"), *c(r)))
        for r in d["usage_interfaces"]:
            db.execute("INSERT INTO usage_interface(provider_id,kind,endpoint,freshness,reliability,own_measurement_needed,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (p, r["kind"], r.get("endpoint"), r.get("freshness"), r.get("reliability"), int(bool(r.get("own_measurement_needed"))), *c(r)))
        ops = d.get("operations") or {}
        if ops.get("privacy"):
            db.execute("INSERT INTO operations_fact(provider_id,topic,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?)", (p, "privacy", *c(ops["privacy"])))
        for r in ops.get("measured") or []:
            db.execute("INSERT INTO operations_fact(provider_id,topic,model_id,task_class,status,source_ids,checked_at,rev_from,data) VALUES(?,?,?,?,?,?,?,?,?)", (p, "measured", r.get("model_id"), r.get("task_class"), "measured", "[]", None, 1, J(r)))

def update_price(db, provider, model, component, new_amount, actor="hausmeister", reason="price change", fetch_id=None, variant=""):
    """Close current row, insert new, log change, all in ONE revision (atomic)."""
    with db:
        rev = db.execute("SELECT COALESCE(MAX(rev_id),0)+1 FROM revision").fetchone()[0]
        db.execute("INSERT INTO revision VALUES(?,?,?,?,NULL)", (rev, now(), actor, reason))
        old = db.execute("SELECT * FROM price WHERE provider_id=? AND model_id=? AND component=? AND quality_tier='' AND variant=? AND rev_to IS NULL AND status!='unknown'", (provider, model, component, variant)).fetchone()
        db.row_factory = None
        cols = [x[1] for x in db.execute("PRAGMA table_info(price)")]
        new = dict(zip(cols, old)); row_id = new.pop("row_id")
        db.execute("UPDATE price SET rev_to=? WHERE row_id=?", (rev, row_id))
        new["amount"] = new_amount; new["rev_from"] = rev; new["rev_to"] = None
        d = json.loads(new["data"]); d["price"]["amount"] = new_amount; new["data"] = J(d)
        db.execute(f"INSERT INTO price({','.join(new)}) VALUES({','.join('?'*len(new))})", list(new.values()))
        db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,old_data,new_data,fetch_id) VALUES(?,?,?,?,?,?,?)",
                   (rev, "price", f"{provider}|{model}|{component}|{variant}", "update", dict(zip(cols, old))["data"], new["data"], fetch_id))
    return rev

def delta(db, since_rev):
    return db.execute("SELECT rev_id,table_name,row_key,op FROM change_log WHERE rev_id>? ORDER BY change_id", (since_rev,)).fetchall()

if __name__ == "__main__":
    db = sqlite3.connect(":memory:"); db.execute("PRAGMA foreign_keys=ON")
    load(db)
    for t in ["provider","source","source_fetch","access","model","plan","price","limit_rule","usage_interface","operations_fact"]:
        print(t, db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    p = db.execute("SELECT provider_id,model_id,component,amount FROM v_price WHERE status='official' AND amount IS NOT NULL AND component='input' LIMIT 1").fetchone()
    print("before", p)
    rev = update_price(db, p[0], p[1], p[2], "999")
    print("rev", rev, "current", db.execute("SELECT amount FROM v_price WHERE provider_id=? AND model_id=? AND component=?", (p[0],p[1],p[2])).fetchone(),
          "as-of rev1", db.execute("SELECT amount FROM price WHERE provider_id=? AND model_id=? AND component=? AND rev_from<=1 AND (rev_to IS NULL OR rev_to>1)", (p[0],p[1],p[2])).fetchone())
    print("delta since 1:", delta(db, 1)); print("delta since 2:", delta(db, 2))
    print("fk errors:", db.execute("PRAGMA foreign_key_check").fetchall())

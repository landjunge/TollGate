#!/usr/bin/env python3
"""A06 prototype: price service over the local provider DB -> cost bounds -> proposed Quote ->
trusted registration -> workflow_control reserve/dispatch/settle; KirOS comparison view.
Run from repo root: PYTHONPATH=<tollgate src> python3 docs/architecture/integration_prototype.py"""
import math, os, sqlite3, sys, tempfile, threading
from decimal import Decimal
from dataclasses import replace
from pathlib import Path
sys.path.insert(0, "docs/architecture")
import provider_db_prototype as A01

UNIT_TOKENS = {"1M_tokens": Decimal(1_000_000), "1k_tokens": Decimal(1_000)}
COMP = {"input": "tokens_in", "output": "tokens_out", "cache_read": "cache_read", "cache_write": "cache_write"}

def cost_bound(db, provider, model, **use):
    """Upper bound in micro-USD (ceil). Unknown price/unit/currency -> status 'unknown', never estimated."""
    rev = db.execute("SELECT MAX(rev_id) FROM revision").fetchone()[0]
    total, missing, ids = Decimal(0), [], []
    for comp, key in COMP.items():
        n = int(use.get(key, 0) or 0)
        if n == 0: continue
        rows = db.execute("SELECT row_id,amount,currency,unit FROM v_price WHERE provider_id=? AND model_id=? AND component=?", (provider, model, comp)).fetchall()
        ok = [r for r in rows if r[1] is not None and r[2] == "USD" and r[3] in UNIT_TOKENS]
        if not ok or len(ok) < len(rows):          # any open variant we cannot price -> bound is not provable
            missing.append(comp); continue
        top = max(ok, key=lambda r: Decimal(r[1]) / UNIT_TOKENS[r[3]])   # worst variant
        total += Decimal(top[1]) / UNIT_TOKENS[top[3]] * n * 1_000_000; ids.append(top[0])
    if missing: return {"status": "unknown", "missing": missing, "max_microusd": None}
    return {"status": "ok", "missing": [], "max_microusd": math.ceil(total), "basis": f"tollgate-provider-data:rev{rev}:rows{'-'.join(map(str, ids))}"[:128]}

def slug(model):
    """workflow_control ids allow only [A-Za-z0-9_.:-] (<=128): model ids such as 'anthropic/x@1' need a mapping."""
    import re
    return re.sub(r"[^A-Za-z0-9_.:-]", "_", model)[:128]

def propose_quote(db, adapter_id, provider, model, operation, max_in, max_out, **extra):
    b = cost_bound(db, provider, model, tokens_in=max_in, tokens_out=max_out, **extra)
    if b["status"] != "ok": return None             # no proposal -> control keeps UNBOUNDED_COST
    return {"adapter_id": adapter_id, "provider": provider, "operation": operation, "target_id": slug(model),
            "max_cost_microusd": b["max_microusd"], "price_basis": b["basis"]}

def compare(db, candidates, tokens_in, tokens_out, remaining=None):
    """Read-only view for KirOS: every candidate listed, cost known or 'unknown', never hidden or guessed."""
    out = []
    for prov, model in candidates:
        b = cost_bound(db, prov, model, tokens_in=tokens_in, tokens_out=tokens_out)
        r = (remaining or {}).get(prov)
        out.append({"provider": prov, "model": model, "max_microusd": b["max_microusd"], "cost_status": b["status"], "quota_remaining": r})
    return sorted(out, key=lambda x: (x["max_microusd"] is None, x["max_microusd"] or 0))

if __name__ == "__main__":
    from tollgate.workflow_control import AttemptIdentity, ControlError, Quote, WorkflowControl, WorkflowScope
    tmp = Path(tempfile.mkdtemp()); os.environ["TOLLGATE_HOME"] = str(tmp)
    from tollgate.app_config import load_config; load_config(force=True, root=tmp)
    db = sqlite3.connect(":memory:"); A01.load(db); ok = {}
    m_ok = db.execute("SELECT model_id FROM v_price WHERE provider_id='openrouter' AND component='input' AND amount IS NOT NULL AND unit='1M_tokens' AND currency='USD' AND CAST(amount AS REAL)>0 LIMIT 1").fetchone()[0]
    # 1 exact arithmetic against independent computation
    pin, pout = [Decimal(db.execute("SELECT amount FROM v_price WHERE provider_id='openrouter' AND model_id=? AND component=?", (m_ok, c)).fetchone()[0]) for c in ("input", "output")]
    b = cost_bound(db, "openrouter", m_ok, tokens_in=12345, tokens_out=6789)
    ok["1 bound = ceil(price x tokens), integer micro-USD"] = b["status"] == "ok" and b["max_microusd"] == math.ceil(pin * 12345 + pout * 6789)
    # 2 unknown price -> no bound, no quote (data has no unknown token price, so create one in a copy)
    db.commit(); cp = sqlite3.connect(":memory:"); db.backup(cp)
    cp.execute("UPDATE price SET amount=NULL, status='unknown' WHERE provider_id='openrouter' AND model_id=? AND component='output'", (m_ok,))
    unk = ("openrouter", m_ok, "output")
    ub = cost_bound(cp, "openrouter", m_ok, tokens_in=1000, tokens_out=1000)
    ok["2 unknown price gives 'unknown', no proposal"] = ub["status"] == "unknown" and ub["missing"] == ["output"] and propose_quote(cp, "x", "openrouter", m_ok, "chat", 1000, 1000) is None \
        and cost_bound(cp, "openrouter", m_ok, tokens_in=1000)["status"] == "ok"
    # 3 non-token unit (per minute) is not silently converted
    mn = db.execute("SELECT provider_id,model_id FROM v_price WHERE unit='minute' AND amount IS NOT NULL LIMIT 1").fetchone()
    ok["3 unsupported unit refused (no guess)"] = cost_bound(db, mn[0], mn[1], tokens_in=10)["status"] == "unknown"
    ok["3b model id with '/' maps to a valid target id"] = "/" in m_ok and "/" not in slug(m_ok)
    # 4 integration with workflow_control
    prop = propose_quote(db, "or-chat-v1", "openrouter", m_ok, "chat", 2000, 1000)
    q = Quote(**prop)                                   # trusted registration step
    S = WorkflowScope("p", "w")
    ident = lambda n, **c: replace(AttemptIdentity(S, "t:1", "codex", "codex-lane", n, "a" * 64), **c)
    ctl = WorkflowControl(root=tmp, admission=lambda *_: True, registered_quotes={q.adapter_id: q})
    ctl.configure_budget(S, "codex", "codex-lane", q.max_cost_microusd * 3 + 5)
    ok["4a reserve holds exactly the bound"] = ctl.reserve(ident("a"), q)["state"] == "RESERVED" and ctl.status(S)["budgets"][0]["reserved"] == q.max_cost_microusd
    sent = []
    ctl.dispatch(ident("a"), lambda: sent.append(1))
    actual = cost_bound(db, "openrouter", m_ok, tokens_in=1500, tokens_out=400)["max_microusd"]   # measured usage x price
    st = ctl.settle(ident("a"), actual, "set-a", "usage:evidence-1")
    bu = ctl.status(S)["budgets"][0]
    ok["4b settle with measured usage releases the rest"] = st["state"] == "SETTLED" and bu["spent"] == actual and bu["reserved"] == 0
    # 5 unregistered adapter / unknown cost stays UNBOUNDED_COST
    ctl.reserve(ident("u"), replace(q, adapter_id="not-registered"))
    ok["5 unregistered quote denied (UNBOUNDED_COST)"] = ctl.get_attempt(ident("u"))["reason_code"] == "UNBOUNDED_COST"
    # 6 parallel agents: 8 threads, room for exactly 2 more reservations -> exactly 2 RESERVED, rest DENIED
    ctl2 = WorkflowControl(root=tmp / "p", admission=lambda *_: True, registered_quotes={q.adapter_id: q})
    ctl2.configure_budget(S, "codex", "codex-lane", q.max_cost_microusd * 2 + 1)
    res = []; lk = threading.Lock()
    def run(i):
        s = WorkflowControl(root=tmp / "p", admission=lambda *_: True, registered_quotes={q.adapter_id: q}).reserve(ident(f"par{i}"), q)["state"]
        with lk: res.append(s)
    ts = [threading.Thread(target=run, args=(i,)) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
    ok["6 parallel agents: reservation atomic (2 RESERVED, 6 DENIED)"] = sorted(res) == ["DENIED"] * 6 + ["RESERVED"] * 2
    # 7 overrun incident: actual above bound blocks the lane
    ctl3 = WorkflowControl(root=tmp / "o", admission=lambda *_: True, registered_quotes={q.adapter_id: q}); ctl3.configure_budget(S, "codex", "codex-lane", q.max_cost_microusd * 5)
    ctl3.reserve(ident("o1"), q); ctl3.dispatch(ident("o1"), lambda: None); ctl3.settle(ident("o1"), q.max_cost_microusd + 1, "set-o", "usage:e2")
    ok["7 settlement above bound -> incident, lane blocked"] = ctl3.reserve(ident("o2"), q)["reason_code"] == "ACCOUNTING_MISMATCH"
    # 8 KirOS comparison: cheaper first, unknown last and visible
    m2 = db.execute("SELECT model_id FROM v_price WHERE provider_id='openrouter' AND component='output' AND amount IS NOT NULL AND model_id!=? AND unit='1M_tokens' LIMIT 1", (m_ok,)).fetchone()[0]
    cm = compare(cp, [("openrouter", m_ok), ("openrouter", m2)], 2000, 1000, remaining={"openrouter": 4.2})
    ok["8 compare: all candidates shown, unknown last"] = [c["model"] for c in cm] == [m2, m_ok] and cm[0]["cost_status"] == "ok" and cm[1]["cost_status"] == "unknown" and cm[1]["max_microusd"] is None and cm[0]["quota_remaining"] == 4.2
    # 9 variants: bound uses worst open variant
    v = db.execute("SELECT provider_id,model_id,component FROM v_price WHERE unit='1M_tokens' AND currency='USD' AND amount IS NOT NULL GROUP BY 1,2,3 HAVING COUNT(*)>1 AND SUM(amount IS NULL)=0 LIMIT 1").fetchone()
    if v:
        am = [Decimal(r[0]) for r in db.execute("SELECT amount FROM v_price WHERE provider_id=? AND model_id=? AND component=?", v)]
        use = {COMP[v[2]]: 1_000_000}; bb = cost_bound(db, v[0], v[1], **use)
        ok["9 several open variants -> bound uses the highest"] = bb["status"] == "ok" and bb["max_microusd"] == math.ceil(max(am) * 1_000_000)
    else: ok["9 several open variants (no sample in data)"] = True
    for k, x in ok.items(): print(("PASS " if x else "FAIL ") + k)
    sys.exit(0 if all(ok.values()) else 1)

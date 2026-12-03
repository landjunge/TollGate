"""Independent cross-check of our prices against the LiteLLM community price file (MIT, BerriAI/litellm).

Third-party data is NEVER applied. A disagreement only raises a `crosscheck_mismatch` event (level anomaly) for review: it
means one of the two is wrong, stale, or a different tier/discount. Our values stay official-source values.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from decimal import Decimal

from tollgate.hausmeister.fetch import fetch_raw
from tollgate.providerdb.store import _now

URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
PROVIDER_MAP = {"openai_api": ["openai"], "codex": ["openai"], "claude": ["anthropic"], "google": ["gemini", "vertex_ai-language-models"], "deepseek": ["deepseek"],
                "grok": ["xai"], "minimax": ["minimax"], "qwen": ["dashscope"], "nvidia": ["nvidia_nim"]}
KEYS = {"input": "input_cost_per_token", "output": "output_cost_per_token", "cache_read": "cache_read_input_token_cost"}
TOLERANCE = Decimal("0.001")                    # relative


def parse(raw: bytes) -> dict[tuple[str, str], dict[str, Decimal]]:
    out: dict = {}
    for k, v in json.loads(raw).items():
        if not isinstance(v, dict) or not v.get("litellm_provider"):
            continue
        prices = {c: Decimal(str(v[key])) * 1_000_000 for c, key in KEYS.items() if v.get(key) is not None}
        if prices:
            out.setdefault((v["litellm_provider"], k.split("/", 1)[-1]), prices)
    return out


def compare(db: sqlite3.Connection, ref: dict) -> dict:
    """One comparison per (provider, model, component). Our row set can hold several tiers/variants (peak/off-peak, long context,
    fast mode); the file carries ONE price, so it agrees if ANY of our open rows equals it and disagrees only if none does."""
    matched, mismatches = 0, []
    for prov, lps in PROVIDER_MAP.items():
        groups: dict = {}
        for r in db.execute("SELECT model_id,component,amount FROM v_price WHERE provider_id=? AND component IN ('input','output','cache_read') AND unit='1M_tokens' AND amount IS NOT NULL", (prov,)):
            groups.setdefault((r["model_id"], r["component"]), []).append(Decimal(r["amount"]))
        for (model, comp), amounts in sorted(groups.items()):
            theirs = next((ref[(lp, model)][comp] for lp in lps if (lp, model) in ref and comp in ref[(lp, model)]), None)
            if theirs is None:
                continue
            matched += 1
            if not any(abs(theirs - a) <= a * TOLERANCE for a in amounts):
                lo, hi = min(amounts), max(amounts)
                mismatches.append({"provider": prov, "model": model, "component": comp, "ours": str(lo.normalize()) if lo == hi else f"{lo.normalize()}..{hi.normalize()}",
                                   "litellm": str(theirs.normalize()), "ratio": str((theirs / lo).quantize(Decimal("0.001"))) if lo else None})
    return {"matched": matched, "mismatches": mismatches}


def run(db: sqlite3.Connection, fetch=None) -> dict:
    raw = (fetch or fetch_raw)(URL)
    res = compare(db, parse(raw.body))
    new = 0
    for m in res["mismatches"]:
        ref = f"{m['model']}/{m['component']}"
        msg = f"ours {m['ours']} vs LiteLLM {m['litellm']} per 1M tokens (ratio {m['ratio']}); third-party file, nothing changed - verify at the provider"
        if db.execute("SELECT 1 FROM update_event WHERE kind='crosscheck_mismatch' AND provider_id=? AND ref=? AND message=?", (m["provider"], ref, msg)).fetchone():
            continue
        db.execute("INSERT INTO update_event(level,kind,provider_id,ref,message,created_at) VALUES('anomaly','crosscheck_mismatch',?,?,?,?)", (m["provider"], ref, msg, _now()))
        new += 1
    db.execute("INSERT INTO update_event(level,kind,message,created_at) VALUES('info','crosscheck_done',?,?)",
               (f"LiteLLM sha256 {raw.sha256[:16]}: {res['matched']} prices compared, {len(res['mismatches'])} differ, {new} new events", _now()))
    return {**res, "new_events": new, "sha256": raw.sha256}

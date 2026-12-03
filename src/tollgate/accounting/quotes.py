"""A06/G03: enforceable cost bounds from the tariff data -> workflow_control Quotes.

The price data only PROPOSES; a Quote exists only after trusted registration (`registry`). A price we cannot bound
(unknown, other currency/unit) yields NO quote, so `workflow_control` keeps answering UNBOUNDED_COST for it.
"""
from __future__ import annotations

import math
import re
from decimal import Decimal

from tollgate.workflow_control import Quote

TOKEN_UNITS = {"1M_tokens": Decimal(1_000_000), "1k_tokens": Decimal(1_000), "token": Decimal(1)}
_COMP = {"input": "tokens_in", "output": "tokens_out", "cache_read": "cache_read", "cache_write": "cache_write"}


def slug(model: str) -> str:
    """workflow_control ids allow only [A-Za-z0-9_.:-] (<=128)."""
    return re.sub(r"[^A-Za-z0-9_.:-]", "_", model)[:128]


def cost_bound(pdb, provider: str, model: str, **use) -> dict:
    """Upper bound in micro-USD (rounded up). Worst open variant counts. Unknown/unsupported -> status 'unknown', no value."""
    rev = pdb.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]
    total, missing, ids = Decimal(0), [], []
    for comp, key in _COMP.items():
        n = int(use.get(key, 0) or 0)
        if not n:
            continue
        rows = pdb.execute("SELECT row_id,amount,currency,unit FROM v_price WHERE provider_id=? AND model_id=? AND component=?", (provider, model, comp)).fetchall()
        ok = [r for r in rows if r["amount"] is not None and r["currency"] == "USD" and r["unit"] in TOKEN_UNITS]
        if not ok or len(ok) < len(rows):
            missing.append(comp)
            continue
        top = max(ok, key=lambda r: Decimal(r["amount"]) / TOKEN_UNITS[r["unit"]])
        total += Decimal(top["amount"]) / TOKEN_UNITS[top["unit"]] * n * 1_000_000
        ids.append(top["row_id"])
    if missing:
        return {"status": "unknown", "max_microusd": None, "missing": missing}
    return {"status": "ok", "max_microusd": math.ceil(total), "missing": [], "basis": f"tollgate-provider-data:rev{rev}:rows{'-'.join(map(str, ids))}"[:128]}


def propose_quote(pdb, adapter_id: str, provider: str, model: str, operation: str, max_in: int, max_out: int, *, margin: float = 0.0, **extra) -> Quote | None:
    """`margin` covers price movement since the last data run (live check 2026-12-03: 14 of 1410 OpenRouter rows had moved within
    about an hour, up to -50 % / +8 %). A price that rose after the last sync would otherwise make a settlement exceed its quote."""
    if margin < 0:
        raise ValueError("margin must not be negative")
    b = cost_bound(pdb, provider, model, tokens_in=max_in, tokens_out=max_out, **extra)
    if b["status"] != "ok":
        return None
    return Quote(adapter_id, provider, operation, slug(model), math.ceil(Decimal(b["max_microusd"]) * (1 + Decimal(str(margin)))), b["basis"] + (f":margin{margin:g}" if margin else ""))


def registry(pdb, specs: list[dict], margin: float = 0.0) -> dict[str, Quote]:
    """Trusted host configuration: specs -> {adapter_id: Quote} for exactly those that can be bounded. Collisions are refused."""
    out: dict[str, Quote] = {}
    for sp in specs:
        q = propose_quote(pdb, sp["adapter_id"], sp["provider"], sp["model"], sp.get("operation", "chat"), sp["max_in"], sp["max_out"], margin=sp.get("margin", margin))
        if q is None:
            continue
        if sp["adapter_id"] in out:
            raise ValueError(f"duplicate adapter_id {sp['adapter_id']}")
        out[sp["adapter_id"]] = q
    return out

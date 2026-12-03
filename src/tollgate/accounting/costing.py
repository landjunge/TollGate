"""T05: cost of usage for every billing type we can price, with quality kept apart.

Rules: no price / unit we cannot convert / unknown price -> that part is UNKNOWN (never guessed). A total with an unknown part
is unknown too (its known lower bound is reported separately as `floor`). Estimated and measured usage are never merged.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

# unit -> (family, factor to the family base unit)
UNITS = {
    "token": ("tokens", Decimal(1)), "1k_tokens": ("tokens", Decimal(1_000)), "1M_tokens": ("tokens", Decimal(1_000_000)),
    "second": ("seconds", Decimal(1)), "video_second": ("seconds", Decimal(1)), "minute": ("seconds", Decimal(60)), "hour": ("seconds", Decimal(3600)),
    "image": ("images", Decimal(1)), "request": ("requests", Decimal(1)),
    "search": ("searches", Decimal(1)), "1k_searches": ("searches", Decimal(1_000)),
}
# 'character' (ambiguous per-1/1k/1M in the sources), 'credit', 'month' are deliberately NOT convertible -> unknown.


def _row_basis(rows) -> str:
    return ",".join(str(r["row_id"]) for r in rows)


def price_parts(pdb, provider: str, model: str, units: dict, variant: str = "", quality_tier: str = "") -> list[dict]:
    parts = []
    for comp, u in units.items():
        qty, unit = Decimal(str(u["quantity"])), u["unit"]
        part = {"component": comp, "quantity": str(qty), "unit": unit, "cost_microusd": None, "status": None, "price_status": None, "row_id": None, "unit_price": None}
        fam = UNITS.get(unit)
        rows = pdb.execute("SELECT row_id,amount,currency,unit,status FROM v_price WHERE provider_id=? AND model_id=? AND component=? AND quality_tier=? AND variant=?",
                           (provider, model, comp, quality_tier, variant)).fetchall()
        if not rows:
            part["status"] = "no_price"
        elif fam is None:
            part["status"] = "unit_unsupported"
        else:
            match = [r for r in rows if UNITS.get(r["unit"], (None,))[0] == fam[0]]
            if not match:
                part["status"] = "unit_mismatch"
            else:
                r = match[0]
                part.update(row_id=r["row_id"], price_status=r["status"], unit_price=f"{r['amount']} {r['currency']}/{r['unit']}")
                if r["amount"] is None:
                    part["status"] = "price_unknown"
                elif r["currency"] != "USD":
                    part["status"] = "currency_unsupported"
                else:
                    base_qty = qty * fam[1]
                    per_base = Decimal(r["amount"]) / UNITS[r["unit"]][1]
                    part["cost_microusd"] = int((base_qty * per_base * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                    part["status"] = "priced"
        parts.append(part)
    return parts


def cost(pdb, provider: str, model: str, units: dict, usage_quality: str, *, variant: str = "", reported_microusd: int | None = None, rev: int | None = None) -> dict:
    """-> {microusd|None, floor, quality, parts, basis}. quality: measured (provider-reported cost) | derived | estimated | unknown."""
    if reported_microusd is not None:
        return {"microusd": int(reported_microusd), "floor": int(reported_microusd), "quality": "measured", "parts": [], "basis": "provider-reported"}
    parts = price_parts(pdb, provider, model, units, variant)
    floor = sum(p["cost_microusd"] or 0 for p in parts)
    allp = bool(parts) and all(p["status"] == "priced" for p in parts)
    if not allp or usage_quality == "unknown":
        return {"microusd": None, "floor": floor, "quality": "unknown", "parts": parts, "basis": _basis(pdb, parts, rev)}
    q = "estimated" if usage_quality == "estimated" else "derived"          # measured/observed usage x list price = derived
    return {"microusd": floor, "floor": floor, "quality": q, "parts": parts, "basis": _basis(pdb, parts, rev)}


def _basis(pdb, parts, rev):
    r = rev if rev is not None else pdb.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]
    return f"tollgate-provider-data:rev{r}:rows{'-'.join(str(p['row_id']) for p in parts if p['row_id'])}"


def tokens(inp: int = 0, out: int = 0, cache_read: int = 0, cache_write: int = 0) -> dict:
    u = {}
    for comp, n in (("input", inp), ("output", out), ("cache_read", cache_read), ("cache_write", cache_write)):
        if n:
            u[comp] = {"quantity": n, "unit": "token"}
    return u

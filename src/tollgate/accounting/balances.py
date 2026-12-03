"""Provider balances into the accounting (T04, A02 read_usage). Reuses the existing provider modules; nothing is estimated."""
from __future__ import annotations

from decimal import Decimal

from tollgate.accounting import usage


def refresh_openrouter(adb, account: str, credits_fn=None) -> dict:
    """Book the key's remaining credit (GET /key via tollgate.openrouter.credits) as a MEASURED snapshot.
    A key without a spending cap exposes no remaining credit -> an UNKNOWN snapshot (honest, not 0, not guessed)."""
    if credits_fn is None:
        from tollgate.openrouter import credits as credits_fn  # noqa: PLC0415
    cr = credits_fn()
    if not cr.get("ok"):
        return {"booked": False, "reason": cr.get("error") or "provider call failed"}
    rem = cr.get("limit_remaining")
    if rem is None:
        sid = usage.add_balance(adb, account, amount_microusd=None, quality="unknown", source="openrouter /key: key has no spending cap, remaining credit not exposed")
        return {"booked": True, "snap_id": sid, "quality": "unknown"}
    micro = int((Decimal(str(rem)) * 1_000_000).to_integral_value())
    sid = usage.add_balance(adb, account, amount_microusd=micro, quality="measured", source="openrouter /key limit_remaining")
    return {"booked": True, "snap_id": sid, "quality": "measured", "remaining_microusd": micro}

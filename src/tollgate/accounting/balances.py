"""Provider balances into the accounting (T04, A02 read_usage). Reuses the existing provider modules; nothing is estimated."""
from __future__ import annotations

from decimal import Decimal

from tollgate.accounting import accounts, usage


def refresh_openrouter(adb, account: str, credits_fn=None) -> dict:
    """Book a snapshot from this account's exact environment reference."""
    unavailable = {"booked": False, "reason": "account credit unavailable"}
    binding = accounts.openrouter_credit_binding(adb, account)
    if binding is None:
        return unavailable
    env, source = binding
    if credits_fn is None:
        from tollgate.openrouter import credits as credits_fn  # noqa: PLC0415
    cr = credits_fn(force_env=env)
    if not cr.get("ok") or cr.get("env") != env:
        return unavailable
    rem = cr.get("limit_remaining")
    amount = None if rem is None else int((Decimal(str(rem)) * 1_000_000).to_integral_value())
    quality = "unknown" if amount is None else "measured"
    adb.execute("BEGIN IMMEDIATE")
    try:
        if accounts.openrouter_credit_binding(adb, account) != binding:
            adb.rollback()
            return unavailable
        sid = usage.add_balance(adb, account, amount_microusd=amount, quality=quality, source=source)
        adb.commit()
    except BaseException:
        adb.rollback()
        raise
    result = {"booked": True, "snap_id": sid, "quality": quality}
    if amount is not None:
        result["remaining_microusd"] = amount
    return result

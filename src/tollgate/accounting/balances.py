"""Provider balances into the accounting (T04, A02 read_usage). Reuses the existing provider modules; nothing is estimated."""
from __future__ import annotations

from contextlib import closing
from decimal import Decimal
import sqlite3

from tollgate.accounting import accounts, db, usage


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


def read_openrouter_balance(account: str, *, credential_ref: str) -> dict:
    """Read only a stored USD balance with exact account and credential provenance."""
    unavailable = {"account_id": account, "status": "unavailable"}
    path = db.db_path()
    if not path.is_file():
        return unavailable
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        binding = accounts.openrouter_credit_binding(connection, account)
        if binding is None or credential_ref != "env:" + binding[0]:
            return unavailable
        remaining = usage.credit_remaining(connection, account, expected_source=binding[1])
        if remaining.get("known") is not True:
            return unavailable
        return {
            "account_id": account, "status": "observed", "currency": "USD",
            "remaining_microusd": remaining["remaining_microusd"],
            "as_of": remaining["as_of"], "certain": remaining["certain"],
        }

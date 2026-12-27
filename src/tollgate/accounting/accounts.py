"""T03: provider accounts (access kind, subscription plan, credential REFERENCE). Keys live in 4AllPass/env, never here."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from typing import Callable

from tollgate.accounting.db import now

REF = re.compile(r"(env|4allpass|keyfile):[A-Za-z0-9_.\-]{1,128}\Z")
ID = re.compile(r"[A-Za-z0-9_.\-]{1,64}\Z")
ENV_REF = re.compile(r"env:([A-Za-z_][A-Za-z0-9_]{0,127})\Z")
OPENROUTER_CREDIT_SOURCE = "openrouter /key ref:"
LEGACY_OPENROUTER_CREDIT_SOURCE = "openrouter /key limit_remaining"


class AccountError(ValueError):
    pass


def default_resolver(ref: str) -> bool | None:
    """True/False when TollGate itself can tell; None when only the vault can (see accounting.credentials)."""
    from tollgate.accounting import credentials

    return credentials.present(ref)


def _provider_known(pdb, provider_id):
    if pdb is None or not pdb.execute("SELECT 1 FROM provider LIMIT 1").fetchone():
        return True                                         # no tariff copy yet: cannot check, allow
    return bool(pdb.execute("SELECT 1 FROM provider WHERE provider_id=?", (provider_id,)).fetchone())


def add_account(adb: sqlite3.Connection, account_id: str, provider_id: str, access_kind: str, *, credential_ref: str = "",
                plan_id: str | None = None, label: str = "", note: str = "", pdb=None) -> None:
    if not ID.fullmatch(account_id or ""):
        raise AccountError("invalid account id")
    if credential_ref and not REF.fullmatch(credential_ref):
        raise AccountError("credential_ref must be a reference (env:NAME, 4allpass:ID, keyfile:NAME), never a key value")
    if not _provider_known(pdb, provider_id):
        raise AccountError(f"unknown provider {provider_id}")
    if plan_id and pdb is not None and pdb.execute("SELECT 1 FROM provider LIMIT 1").fetchone() and not pdb.execute("SELECT 1 FROM v_plan WHERE provider_id=? AND plan_id=?", (provider_id, plan_id)).fetchone():
        raise AccountError(f"unknown plan {plan_id} for {provider_id}")
    if access_kind == "subscription" and not plan_id:
        raise AccountError("a subscription account needs a plan_id")
    try:
        adb.execute("INSERT INTO account(account_id,provider_id,label,access_kind,credential_ref,plan_id,enabled,created_at,note) VALUES(?,?,?,?,?,?,1,?,?)",
                    (account_id, provider_id, label, access_kind, credential_ref, plan_id, now(), note))
    except sqlite3.IntegrityError as e:
        raise AccountError("account exists or invalid access_kind") from e


def update_account(adb, account_id: str, **fields) -> None:
    allowed = {"label", "credential_ref", "plan_id", "enabled", "note"}
    if not set(fields) <= allowed:
        raise AccountError(f"cannot change {sorted(set(fields) - allowed)}")
    if "credential_ref" in fields and fields["credential_ref"] and not REF.fullmatch(fields["credential_ref"]):
        raise AccountError("credential_ref must be a reference, never a key value")
    if not fields:
        return
    n = adb.execute(f"UPDATE account SET {','.join(k + '=?' for k in fields)} WHERE account_id=?", [*fields.values(), account_id]).rowcount
    if not n:
        raise AccountError("unknown account")


def remove_account(adb, account_id: str) -> str:
    """Accounts with recorded usage are disabled, not deleted (history stays attributable)."""
    if adb.execute("SELECT 1 FROM usage_event WHERE account_id=? LIMIT 1", (account_id,)).fetchone():
        update_account(adb, account_id, enabled=0)
        return "disabled"
    if not adb.execute("DELETE FROM account WHERE account_id=?", (account_id,)).rowcount:
        raise AccountError("unknown account")
    return "deleted"


def list_accounts(adb, pdb=None, resolver: Callable[[str], bool | None] = default_resolver) -> list[dict]:
    out = []
    for r in adb.execute("SELECT * FROM account ORDER BY provider_id, account_id"):
        a = dict(r)
        a["credential"] = {"ref": a.pop("credential_ref"), "present": resolver(r["credential_ref"]) if r["credential_ref"] else False}
        if pdb is not None:
            a["models"] = pdb.execute("SELECT COUNT(*) FROM v_model WHERE provider_id=?", (r["provider_id"],)).fetchone()[0]
            plan = pdb.execute("SELECT plan_id,price_amount,currency,price_unit,status FROM v_plan WHERE provider_id=? AND plan_id=?", (r["provider_id"], r["plan_id"])).fetchone() if r["plan_id"] else None
            a["plan"] = dict(plan) if plan else None
        out.append(a)
    return out


def _unique_openrouter_account(adb: sqlite3.Connection, account_id: str):
    return adb.execute(
        "SELECT a.credential_ref,a.access_kind FROM account a WHERE a.account_id=? "
        "AND a.provider_id='openrouter' AND a.enabled=1 "
        "AND NOT EXISTS (SELECT 1 FROM account other WHERE other.account_id<>a.account_id "
        "AND other.provider_id=a.provider_id AND other.enabled=1 AND other.credential_ref=a.credential_ref)",
        (account_id,),
    ).fetchone()


def openrouter_vault_reference(adb: sqlite3.Connection, account_id: str) -> str | None:
    """Check only the unique owner reference. Never resolve a vault secret or imply credit."""
    row = _unique_openrouter_account(adb, account_id)
    if row is None or row["access_kind"] != "api":
        return None
    ref = row["credential_ref"]
    if not isinstance(ref, str) or not re.fullmatch(r"4allpass:[a-f0-9]{64}", ref):
        return None
    return ref


def openrouter_credit_binding(adb: sqlite3.Connection, account_id: str) -> tuple[str, str] | None:
    """Return the exact service environment name and snapshot provenance for this account."""
    row = _unique_openrouter_account(adb, account_id)
    if row is None or not (match := ENV_REF.fullmatch(row["credential_ref"])):
        return None
    ref_digest = hashlib.sha256(row["credential_ref"].encode()).hexdigest()
    return match[1], OPENROUTER_CREDIT_SOURCE + ref_digest

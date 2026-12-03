"""Credential REFERENCES -> presence / (adapter-internal) value. Development-phase rule (Daniel, 2026-12-03): as long as the
vault (4AllPass) is open in development, its keys may be read; that is switched on explicitly with TOLLGATE_4ALLPASS_OPEN=1.

`4allpass:<NAME>` resolves like the other key sources TollGate already has (env / Key.txt via `secrets.load_keys`), because in the
development phase the vault's keys arrive there. Without the flag a 4allpass: reference is UNKNOWN (None), never guessed.
Values never leave this module except to adapters through `value()`; APIs and logs only ever see presence.
"""
from __future__ import annotations

import os

from tollgate import secrets as _secrets

FLAG = "TOLLGATE_4ALLPASS_OPEN"


def dev_open() -> bool:
    return (os.environ.get(FLAG) or "").strip().lower() in ("1", "true", "yes", "on")


def _lookup(name: str) -> str:
    v = (os.environ.get(name) or "").strip()
    if v:
        return v
    return (_secrets.load_keys(apply_environ=False).get(name) or "").strip()


def value(ref: str) -> str | None:
    """Adapter-internal. None when the reference cannot be resolved here."""
    kind, _, name = ref.partition(":")
    if kind in ("env", "keyfile"):
        return _lookup(name) or None
    if kind == "4allpass" and dev_open():
        return _lookup(name) or None
    return None


def present(ref: str) -> bool | None:
    """True/False when we can tell; None when only the vault can (4allpass: without the dev-open flag)."""
    kind = ref.partition(":")[0]
    if kind == "4allpass" and not dev_open():
        return None
    return value(ref) is not None

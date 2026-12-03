"""Principals, roles, audit (A05). Lives in its own auth.db, never in the tariff database."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import stat
from pathlib import Path

from tollgate.providerdb.store import _now

PERMS = {
    "reader": {"sync.read", "data.read"},
    "operator": {"sync.read", "data.read", "status.read", "held.release", "held.reject", "event.ack", "update.run"},
    "admin": {"sync.read", "data.read", "status.read", "held.release", "held.reject", "event.ack", "update.run", "token.manage", "adapter.register"},
}
_N, _R, _P = 2**14, 8, 1
_DDL = """
CREATE TABLE IF NOT EXISTS principal(id TEXT PRIMARY KEY, role TEXT NOT NULL, salt TEXT NOT NULL, hash TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT, label TEXT);
CREATE TABLE IF NOT EXISTS audit(n INTEGER PRIMARY KEY, at TEXT, principal TEXT, action TEXT, allowed INTEGER, detail TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
"""
_DUMMY_SALT = os.urandom(16)


class Denied(PermissionError):
    pass


def _hash(secret: str, salt: bytes) -> str:
    return hashlib.scrypt(secret.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32).hex()


def open_auth(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), isolation_level=None, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    if str(path) != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    db.executescript(_DDL)
    return db


def add_principal(db: sqlite3.Connection, pid: str, role: str, label: str = "") -> str:
    """Returns the token `id:secret` ONCE; only a salted scrypt hash is stored."""
    if role not in PERMS:
        raise ValueError("unknown role")
    if not pid or ":" in pid:
        raise ValueError("invalid principal id")
    secret = secrets.token_urlsafe(24)
    salt = os.urandom(16)
    db.execute("INSERT INTO principal VALUES(?,?,?,?,1,?,?)", (pid, role, salt.hex(), _hash(secret, salt), _now(), label))
    return f"{pid}:{secret}"


def revoke(db: sqlite3.Connection, pid: str) -> None:
    db.execute("UPDATE principal SET enabled=0 WHERE id=?", (pid,))


def authenticate(db: sqlite3.Connection, token: str | None) -> tuple[str, str] | None:
    pid, _, sec = (token or "").partition(":")
    row = db.execute("SELECT id,role,salt,hash,enabled FROM principal WHERE id=?", (pid,)).fetchone()
    salt = bytes.fromhex(row["salt"]) if row else _DUMMY_SALT                # same work for unknown ids
    ok = hmac.compare_digest(_hash(sec, salt), row["hash"] if row else "0" * 64)
    return (row["id"], row["role"]) if row and ok and row["enabled"] else None


def audit(db: sqlite3.Connection, who: str, action: str, allowed: bool, detail: str = "") -> None:
    db.execute("INSERT INTO audit(at,principal,action,allowed,detail) VALUES(?,?,?,?,?)", (_now(), who, action, int(allowed), detail))


def authorize(db: sqlite3.Connection, token: str | None, action: str, detail: str = "") -> tuple[str, str]:
    p = authenticate(db, token)
    allowed = bool(p) and action in PERMS[p[1]]
    audit(db, p[0] if p else "anonymous", action, allowed, detail)          # the token text is never logged
    if not allowed:
        raise Denied("denied")
    return p


def token_file_ok(path: str | Path) -> bool:
    """Client token file must be owner-only."""
    return not (os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO))

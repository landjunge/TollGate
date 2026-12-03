"""S06: forward-only schema migrations. Each step runs in its own transaction; a failure leaves the old version intact."""
from __future__ import annotations

import sqlite3
from typing import Callable

from tollgate.providerdb import store

# from_version -> function(db) performing the step to from_version + 1 (schema_info is updated by migrate()).
MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {}


class MigrationError(store.ProviderDBError):
    pass


def pending(db: sqlite3.Connection, target: int | None = None, registry: dict | None = None) -> list[int]:
    reg = MIGRATIONS if registry is None else registry
    have, target = store.schema_version(db), target or store.SCHEMA_VERSION
    if have is None:
        raise MigrationError("not a provider database")
    if have > target:
        raise store.SchemaTooNew(f"database schema {have} is newer than {target}")
    steps = list(range(have, target))
    missing = [s for s in steps if s not in reg]
    if missing:
        raise MigrationError(f"no migration from version {missing[0]}")
    return steps


def migrate(db: sqlite3.Connection, target: int | None = None, registry: dict | None = None) -> int:
    """Apply all pending steps. Take a backup first (backup.backup) – the caller's job, enforced by the CLI/service."""
    reg = MIGRATIONS if registry is None else registry
    steps = pending(db, target, reg)
    for s in steps:
        db.execute("BEGIN IMMEDIATE")
        try:
            reg[s](db)
            db.execute("UPDATE schema_info SET v=? WHERE k='schema_version'", (str(s + 1),))
            bad = db.execute("PRAGMA foreign_key_check").fetchall()
            if bad:
                raise MigrationError(f"foreign key errors after step {s}->{s + 1}")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return store.schema_version(db)

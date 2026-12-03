"""S07: operating status (health, resources, warnings) and log hygiene. Read-only; nothing here throttles or blocks."""
from __future__ import annotations

import json
import logging
import os
import resource
import shutil
import sqlite3
import time
from pathlib import Path

from tollgate.providerdb import store
from tollgate.redact import redact_secrets

_START = time.time()
BACKUP_MAX_AGE_S = 36 * 3600
DISK_FREE_WARN = 0.10
WAL_WARN_BYTES = 100 * 2**20


def _last_backup_age(backup_dir: Path) -> float | None:
    ms = sorted(backup_dir.glob("provider-*.json")) if backup_dir.exists() else []
    if not ms:
        return None
    return time.time() - ms[-1].stat().st_mtime


def snapshot(data_dir: str | Path, db: sqlite3.Connection, backup_dir: str | Path | None = None) -> dict:
    d = Path(data_dir)
    bdir = Path(backup_dir) if backup_dir else d.parent / "backups"
    dbf = d / "provider.db"
    wal = d / "provider.db-wal"
    usage = shutil.disk_usage(d)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_kb = rss // 1024 if os.uname().sysname == "Darwin" else rss         # macOS reports bytes, Linux KiB
    age = _last_backup_age(bdir)
    held = db.execute("SELECT COUNT(*) FROM held_change WHERE state='held'").fetchone()[0]
    stale = db.execute("SELECT COUNT(*) FROM source_health WHERE stale=1").fetchone()[0]
    ev = {r[0]: r[1] for r in db.execute("SELECT level,COUNT(*) FROM update_event WHERE ack_at IS NULL GROUP BY 1")}
    s = {"ok": True, "uptime_s": int(time.time() - _START), "schema": store.schema_version(db), "rev": store.current_rev(db),
         "epoch": db.execute("SELECT v FROM schema_info WHERE k='epoch'").fetchone()[0],
         "db_bytes": dbf.stat().st_size if dbf.exists() else 0, "wal_bytes": wal.stat().st_size if wal.exists() else 0,
         "disk_free_bytes": usage.free, "disk_free_ratio": round(usage.free / usage.total, 4), "rss_kb": rss_kb,
         "held_changes": held, "stale_sources": stale, "open_events": ev, "last_backup_age_s": None if age is None else int(age)}
    w = []
    if age is None or age > BACKUP_MAX_AGE_S:
        w.append("no_recent_backup")
    if s["disk_free_ratio"] < DISK_FREE_WARN:
        w.append("disk_low")
    if s["wal_bytes"] > WAL_WARN_BYTES:
        w.append("wal_large")
    if stale:
        w.append("stale_sources")
    if held:
        w.append("held_changes_waiting")
    s["warnings"] = w
    return s


class RedactFilter(logging.Filter):
    """Last line of defence: anything that looks like a credential is masked before it reaches a log handler."""
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_secrets(record.getMessage())
        record.args = ()
        return True


def install_log_redaction(logger: logging.Logger | None = None) -> None:
    lg = logger or logging.getLogger()
    for h in lg.handlers:
        if not any(isinstance(f, RedactFilter) for f in h.filters):
            h.addFilter(RedactFilter())

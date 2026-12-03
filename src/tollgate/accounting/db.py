"""accounting.db: SQLite WAL, append-only usage events, schema versioned."""
from __future__ import annotations

import datetime
import sqlite3
import time
from pathlib import Path

from tollgate.paths import user_dir

SCHEMA_VERSION = 1
QUALITIES = ("measured", "observed", "estimated", "unknown")

DDL = """
CREATE TABLE schema_info (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE account (
  account_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
  access_kind TEXT NOT NULL CHECK (access_kind IN ('api','cli','subscription')),
  credential_ref TEXT NOT NULL DEFAULT '',          -- reference only: env:NAME | 4allpass:ID | keyfile:NAME (never a key value)
  plan_id TEXT, enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE usage_event (
  event_id INTEGER PRIMARY KEY, ts TEXT NOT NULL, provider_id TEXT NOT NULL, model_id TEXT NOT NULL DEFAULT '', account_id TEXT NOT NULL DEFAULT '',
  consumer TEXT NOT NULL DEFAULT '', project_id TEXT NOT NULL DEFAULT '', task_id TEXT NOT NULL DEFAULT '', agent_id TEXT NOT NULL DEFAULT '',
  units TEXT NOT NULL,                              -- JSON {component: {"quantity": n, "unit": "1M_tokens"|"token"|...}} reported usage
  usage_quality TEXT NOT NULL CHECK (usage_quality IN ('measured','observed','estimated','unknown')),
  cost_microusd INTEGER,                            -- NULL = unknown (never guessed)
  cost_floor_microusd INTEGER NOT NULL DEFAULT 0,   -- known lower bound when the total is unknown
  cost_quality TEXT NOT NULL CHECK (cost_quality IN ('measured','derived','estimated','unknown')),
  price_basis TEXT NOT NULL DEFAULT '',             -- provider-data revision + rows used
  outcome TEXT CHECK (outcome IN ('success','failure')), duration_ms INTEGER, evidence_ref TEXT NOT NULL DEFAULT '',
  CHECK ((cost_microusd IS NULL) = (cost_quality = 'unknown')));
CREATE UNIQUE INDEX u_usage_evidence ON usage_event(evidence_ref) WHERE evidence_ref != '';   -- idempotent reporting (one event per evidence)
CREATE INDEX i_usage_ts ON usage_event(ts);
CREATE INDEX i_usage_prov ON usage_event(provider_id, ts);
CREATE TRIGGER usage_no_delete BEFORE DELETE ON usage_event BEGIN SELECT RAISE(ABORT,'usage_event is append-only'); END;
CREATE TRIGGER usage_no_update BEFORE UPDATE ON usage_event WHEN OLD.outcome IS NOT NULL OR (NEW.outcome IS NULL AND OLD.outcome IS NULL AND (OLD.cost_microusd IS NOT NEW.cost_microusd OR OLD.units IS NOT NEW.units OR OLD.ts IS NOT NEW.ts))
  BEGIN SELECT RAISE(ABORT,'usage_event is append-only (outcome may be set once)'); END;
CREATE TABLE balance_snapshot (
  snap_id INTEGER PRIMARY KEY, account_id TEXT NOT NULL, as_of TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('credit','quota')),
  amount_microusd INTEGER, currency TEXT NOT NULL DEFAULT 'USD',
  quality TEXT NOT NULL CHECK (quality IN ('measured','observed','estimated','unknown')), source TEXT NOT NULL DEFAULT '',
  CHECK ((amount_microusd IS NULL) = (quality = 'unknown')));
CREATE TABLE budget_policy (
  policy_id INTEGER PRIMARY KEY, scope TEXT NOT NULL CHECK (scope IN ('global','provider','account','project')), scope_id TEXT NOT NULL DEFAULT '',
  win TEXT NOT NULL CHECK (win IN ('day','month')), limit_microusd INTEGER NOT NULL CHECK (limit_microusd >= 0),
  warn_ratio REAL NOT NULL DEFAULT 0.8 CHECK (warn_ratio > 0 AND warn_ratio <= 1), mode TEXT NOT NULL DEFAULT 'warn' CHECK (mode IN ('warn','hard')),
  enabled INTEGER NOT NULL DEFAULT 1, UNIQUE (scope, scope_id, win));
CREATE TABLE budget_alert (alert_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL, period TEXT NOT NULL, level TEXT NOT NULL CHECK (level IN ('warn','exceeded')),
  created_at TEXT NOT NULL, detail TEXT NOT NULL, UNIQUE (policy_id, period, level));
"""


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def db_path(root: Path | None = None) -> Path:
    return user_dir(root) / "accounting.db"


def connect(path: str | Path | None = None, *, root: Path | None = None) -> sqlite3.Connection:
    p = ":memory:" if str(path) == ":memory:" else Path(path or db_path(root))
    if p != ":memory:":
        p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(p), isolation_level=None, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if p != ":memory:":
        for _ in range(100):                                        # WAL switch needs an exclusive lock (see providerdb.store)
            try:
                if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                    db.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as e:
                if "locked" not in str(e):
                    raise
                time.sleep(0.05)
    db.execute("BEGIN IMMEDIATE")
    try:
        have = db.execute("SELECT 1 FROM sqlite_master WHERE name='schema_info'").fetchone()
        if not have:
            for stmt in _split(DDL):
                db.execute(stmt)
            db.execute("INSERT INTO schema_info VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
        else:
            v = int(db.execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()[0])
            if v > SCHEMA_VERSION:
                raise RuntimeError(f"accounting.db schema {v} is newer than supported {SCHEMA_VERSION}")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    if p != ":memory:":
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return db


def _split(script: str):
    buf = ""
    for line in script.splitlines():
        buf += line + "\n"
        if sqlite3.complete_statement(buf):
            if buf.strip():
                yield buf.strip()
            buf = ""

"""SQLite store for the provider tariff database (server and local copy share one schema)."""
from __future__ import annotations

import datetime
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 1
RECORD_SCHEMA = "tollgate-provider-data-v1"
_SQL = Path(__file__).with_name("sql")


class ProviderDBError(RuntimeError):
    pass


class SchemaTooNew(ProviderDBError):
    """Database was written by a newer TollGate: refuse to touch it (A04: keep the old copy in use)."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _script(name: str) -> str:
    return (_SQL / name).read_text(encoding="utf-8")


def _enable_wal(db: sqlite3.Connection) -> None:
    """Switching the journal mode needs an exclusive lock that busy_timeout does not cover: retry, it is persistent once set."""
    import time
    for _ in range(100):
        try:
            if db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal":
                return
            db.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as e:
            if "locked" not in str(e):
                raise
            time.sleep(0.05)
    raise ProviderDBError("could not switch the database to WAL mode (locked)")


def server_directory(directory: str | Path, *, bootstrap: bool = False,
                     require_auth: bool = True) -> Path:
    """Only explicit bootstrap may start with a missing server database."""
    raw = Path(directory)
    if not raw.is_absolute() or raw.is_symlink():
        raise ProviderDBError("Use an absolute, dedicated server data directory")
    root = raw.resolve()
    if root.name.casefold() == "user" or any(
        (root / f).exists() for f in ("User", "provider_sync.json", "accounting.db", "keys_app.json")
    ):
        raise ProviderDBError("A personal directory cannot host server data")
    files = [root / "provider.db"]
    if require_auth:
        files.append(root / "auth.db")
    if bootstrap and not any(p.exists() or p.is_symlink() for p in files):
        if root.exists() and any(root.iterdir()):
            raise ProviderDBError("Bootstrap requires an empty server directory")
        return root
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files):
        raise ProviderDBError("Missing or invalid server database. Check --data-dir.")
    for path in files:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            if path.name == "provider.db":
                if schema_version(db) != SCHEMA_VERSION:
                    raise ProviderDBError("Missing or incompatible server schema")
                check_role(db, server=True)
            elif db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('principal','audit')").fetchone()[0] != 2:
                raise ProviderDBError("Missing server authentication schema")
        finally:
            db.close()
    return root


def check_role(db: sqlite3.Connection, *, server: bool) -> None:
    epoch = db.execute("SELECT 1 FROM schema_info WHERE k='epoch'").fetchone()
    replica = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_state'").fetchone()
    if bool(epoch) != server or bool(replica) == server:
        raise ProviderDBError("Wrong or ambiguous provider database role")


def connect(path: str | Path, *, server: bool = False) -> sqlite3.Connection:
    """Open (and create) a provider DB. WAL + foreign keys; isolation_level=None -> explicit transactions."""
    db = sqlite3.connect(str(path), isolation_level=None, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if schema_version(db) == SCHEMA_VERSION:
            check_role(db, server=server)
        if str(path) != ":memory:":
            _enable_wal(db)
        db.execute("PRAGMA synchronous=FULL" if server else "PRAGMA synchronous=NORMAL")
        init_schema(db, server=server)
        check_role(db, server=server)
        return db
    except BaseException:
        db.close()
        raise


def schema_version(db: sqlite3.Connection) -> int | None:
    t = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_info'").fetchone()
    if not t:
        return None
    r = db.execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()
    return int(r[0]) if r else None


def init_schema(db: sqlite3.Connection, *, server: bool = False) -> None:
    """Create the schema on an empty DB; refuse a newer one; migrations (S06) hook in here."""
    have = schema_version(db)
    if have is None:
        db.execute("BEGIN IMMEDIATE")
        try:
            if schema_version(db) is not None:          # another process created it while we waited for the lock
                db.execute("COMMIT")
                return init_schema(db, server=server)
            for f in ("provider-db-v1.sql", "provider-db-v1-ops.sql") + (("provider-db-v1-server.sql",) if server else ("provider-db-v1-sync.sql",)):
                for stmt in _statements(_script(f)):
                    db.execute(stmt)
            db.execute("INSERT INTO schema_info VALUES('schema_version',?),('record_schema',?)", (str(SCHEMA_VERSION), RECORD_SCHEMA))
            if server:
                db.execute("INSERT INTO schema_info VALUES('epoch',?)", (_new_epoch(),))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    elif have > SCHEMA_VERSION:
        raise SchemaTooNew(f"database schema {have} is newer than supported {SCHEMA_VERSION}")
    elif have < SCHEMA_VERSION:
        raise ProviderDBError(f"database schema {have} needs migration to {SCHEMA_VERSION} (S06)")


def _new_epoch() -> str:
    import uuid
    return "epoch-" + uuid.uuid4().hex[:12]


def _statements(script: str) -> Iterator[str]:
    """Split a SQL script into statements without executescript (which would commit implicitly)."""
    buf = ""
    for line in script.splitlines():
        code = line.split("--", 1)[0] if "'" not in line else line  # comments with quotes are kept intact
        buf += code + "\n"
        if sqlite3.complete_statement(buf):
            if buf.strip().rstrip(";").strip():
                yield buf.strip()
            buf = ""
    if buf.strip():
        raise ProviderDBError("unterminated SQL statement in schema script")


def current_rev(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]


@contextmanager
def open_revision(db: sqlite3.Connection, actor: str, reason: str) -> Iterator[int]:
    """One atomic change batch = one revision. Exception -> everything rolled back, no revision."""
    db.execute("BEGIN IMMEDIATE")
    try:
        rev = current_rev(db) + 1
        db.execute("INSERT INTO revision(rev_id,created_at,actor,reason) VALUES(?,?,?,?)", (rev, _now(), actor, reason))
        yield rev
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def replace_price_row(db: sqlite3.Connection, rev: int, old: dict, new_amount: str | None, fetch_id: int | None = None) -> None:
    """Close `old` at `rev`, insert the new row, log the change. Must run inside open_revision()."""
    new = dict(old)
    row_id = new.pop("row_id")
    db.execute("UPDATE price SET rev_to=? WHERE row_id=?", (rev, row_id))
    new.update(amount=new_amount, rev_from=rev, rev_to=None, status="unknown" if new_amount is None else ("official" if old["status"] == "unknown" else old["status"]))
    d = json.loads(new["data"])
    d.setdefault("price", {})["amount"] = new_amount
    new["data"] = json.dumps(d, ensure_ascii=False, sort_keys=True)
    db.execute(f"INSERT INTO price({','.join(new)}) VALUES({','.join('?' * len(new))})", list(new.values()))
    db.execute("INSERT INTO change_log(rev_id,table_name,row_key,op,old_data,new_data,fetch_id) VALUES(?,?,?,?,?,?,?)",
               (rev, "price", f"{old['provider_id']}|{old['model_id']}|{old['component']}|{old['variant']}", "update", old["data"], new["data"], fetch_id))


def update_price(db: sqlite3.Connection, provider: str, model: str, component: str, new_amount: str | None, *,
                 actor: str = "hausmeister", reason: str = "price change", fetch_id: int | None = None,
                 variant: str = "", quality_tier: str = "", unit: str | None = None) -> int | None:
    """Close the open row of one price key and insert the new one in ONE revision.

    Returns the new revision, or None if the amount is unchanged (no empty revisions).
    `new_amount=None` records an unknown price (status 'unknown', never an estimate).
    """
    sel = ("SELECT * FROM price WHERE provider_id=? AND model_id=? AND component=? AND quality_tier=? AND variant=? "
           "AND rev_to IS NULL" + (" AND unit=?" if unit else ""))
    args = (provider, model, component, quality_tier, variant) + ((unit,) if unit else ())
    rows = db.execute(sel, args).fetchall()
    if len(rows) != 1:
        raise ProviderDBError(f"price key not unique/found ({len(rows)} open rows): {provider}|{model}|{component}|{variant}")
    old = dict(rows[0])
    if old["amount"] == new_amount:
        return None
    with open_revision(db, actor, reason) as rev:
        replace_price_row(db, rev, old, new_amount, fetch_id)
    return rev


def delta(db: sqlite3.Connection, since_rev: int) -> list[tuple]:
    return [tuple(r) for r in db.execute("SELECT rev_id,table_name,row_key,op FROM change_log WHERE rev_id>? ORDER BY change_id", (since_rev,))]


def price_as_of(db: sqlite3.Connection, provider: str, model: str, component: str, rev: int, variant: str = "") -> str | None:
    r = db.execute("SELECT amount FROM price WHERE provider_id=? AND model_id=? AND component=? AND variant=? "
                   "AND rev_from<=? AND (rev_to IS NULL OR rev_to>?)", (provider, model, component, variant, rev, rev)).fetchone()
    return r[0] if r else None

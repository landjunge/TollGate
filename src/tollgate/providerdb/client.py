"""T01/T02: TollGate-side provider data: local copy, authenticated sync (automatic + manual), offline operation.

The local copy is the only thing TollGate reads; the server is optional. A sync failure never blocks a call and never
removes data: it is recorded and shown (age of the copy is information, not a stop).
"""
from __future__ import annotations

import datetime
import json
import os
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from tollgate.paths import user_dir
from tollgate.providerdb import security, store, sync

CONFIG_NAME = "provider_sync.json"
STALE_WARN_DAYS = 7
DEFAULTS = {"enabled": False, "server_url": "", "token_env": "TOLLGATE_SYNC_TOKEN", "token_file": "", "times_per_day": 3, "sync_on_start": True}


class SyncConfigError(RuntimeError):
    pass


def local_db_path(root: Path | None = None) -> Path:
    return user_dir(root) / "provider.db"


def open_local(root: Path | None = None):
    p = local_db_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    return store.connect(p)


def open_local_readonly(root: Path | None = None):
    """Open an existing provider catalogue without creating, migrating or writing it."""
    p = local_db_path(root)
    if not p.is_file():
        raise SyncConfigError("local provider catalogue is not initialized")
    db = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    version = store.schema_version(db)
    if version is None:
        db.close()
        raise SyncConfigError("local provider catalogue has no schema version")
    if version > store.SCHEMA_VERSION:
        db.close()
        raise store.SchemaTooNew(f"database schema {version} is newer than {store.SCHEMA_VERSION}")
    if version < store.SCHEMA_VERSION:
        db.close()
        raise SyncConfigError("local provider catalogue needs migration")
    try:
        store.check_role(db, server=False)
    except store.ProviderDBError:
        db.close()
        raise
    return db


def load_config(root: Path | None = None) -> dict:
    f = user_dir(root) / CONFIG_NAME
    cfg = dict(DEFAULTS)
    if f.exists():
        try:
            cfg.update(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            raise SyncConfigError(f"{CONFIG_NAME} is not valid JSON") from None
    return cfg


def _token(cfg: dict) -> str:
    v = os.environ.get(cfg.get("token_env") or "")
    if v:
        return v.strip()
    tf = cfg.get("token_file")
    if tf:
        if not security.token_file_ok(tf):
            raise SyncConfigError("token file must be readable by the owner only (chmod 600)")
        return Path(tf).read_text().strip()
    raise SyncConfigError("no sync token configured (env var or token_file)")


def _check_url(url: str) -> str:
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")):
        return url.rstrip("/")
    raise SyncConfigError("server_url must be https (plain http only for loopback)")


def http_fetch(cfg: dict) -> Callable:
    base, token = _check_url(cfg["server_url"]), _token(cfg)

    def fetch(since, fetch_since, event_since, max_revs):
        q = {"since": since, "fetch_since": fetch_since, "event_since": event_since}
        if max_revs:
            q["max_revs"] = max_revs
        req = urllib.request.Request(f"{base}/v1/sync/bundle?{urllib.parse.urlencode(q)}", headers={"Authorization": f"Bearer {token}", "User-Agent": "tollgate-client"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise ConnectionError(f"server answered HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ConnectionError(f"server unreachable ({type(e).__name__})") from None
    return fetch


_LOCK = threading.Lock()


def sync_once(root: Path | None = None, *, fetch: Callable | None = None, page_revs: int | None = None) -> dict:
    """One sync run (manual or automatic). Never raises for network/server problems; returns the status."""
    with _LOCK:                                              # one sync at a time
        db = open_local(root)
        try:
            if fetch is None:
                try:
                    fetch = http_fetch(load_config(root))
                except SyncConfigError as e:
                    db.execute("UPDATE sync_state SET last_try_at=?,consecutive_failures=consecutive_failures+1,last_error=? WHERE id=1", (store._now(), f"config: {e}"))
                    return status(root, db)
            r = sync.client_sync(db, fetch, page_revs)
            if r.startswith("failed: epoch_changed"):      # server was restored/rebuilt: replace the copy (A04)
                sync.reset_for_resync(db)
                r = sync.client_sync(db, fetch, page_revs)
            return status(root, db)
        finally:
            db.close()


def status(root: Path | None = None, db=None) -> dict:
    own = db is None
    db = db or open_local(root)
    try:
        st = dict(db.execute("SELECT * FROM sync_state").fetchone())
        age = None
        if st["last_ok_at"]:
            age = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(st["last_ok_at"])).total_seconds()
        return {"synced": bool(st["last_ok_at"]), "rev": st["rev"], "epoch": st["epoch"], "last_ok_at": st["last_ok_at"], "last_try_at": st["last_try_at"],
                "consecutive_failures": st["consecutive_failures"], "last_error": st["last_error"], "age_s": None if age is None else int(age),
                "stale_warning": age is None or age > STALE_WARN_DAYS * 86400,       # information only: never blocks a call
                "models": db.execute("SELECT COUNT(*) FROM v_model").fetchone()[0], "prices": db.execute("SELECT COUNT(*) FROM v_price").fetchone()[0]}
    finally:
        if own:
            db.close()


class AutoSync:
    """Sync at start (if configured) and `times_per_day` times a day. Daemon thread; stop() ends it."""

    def __init__(self, root: Path | None = None):
        self.root, self._stop, self._t = root, threading.Event(), None

    def start(self) -> bool:
        cfg = load_config(self.root)
        if not cfg["enabled"] or not cfg["server_url"]:
            return False
        interval = 86400 / max(1, int(cfg["times_per_day"]))

        def loop():
            if cfg["sync_on_start"]:
                sync_once(self.root)
            while not self._stop.wait(interval):
                sync_once(self.root)
        self._t = threading.Thread(target=loop, name="provider-sync", daemon=True)
        self._t.start()
        return True

    def stop(self):
        self._stop.set()

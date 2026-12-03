"""S06: consistent backups, verified restore, retention. SQLite online backup API (no sqlite3 CLI needed)."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path

from tollgate.providerdb import store


class BackupError(RuntimeError):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _check(path: Path) -> dict:
    """Open read-only and check integrity, foreign keys, schema version; returns facts about the file."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("integrity_check failed")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise BackupError("foreign key errors")
        v = store.schema_version(db)
        if v is None:
            raise BackupError("not a provider database")
        rev = db.execute("SELECT COALESCE(MAX(rev_id),0) FROM revision").fetchone()[0]
        ep = db.execute("SELECT v FROM schema_info WHERE k='epoch'").fetchone()
        return {"schema": v, "rev": rev, "epoch": ep[0] if ep else None}
    finally:
        db.close()


def backup(db_path: str | Path, dest_dir: str | Path, *, keep: int = 14, name: str = "provider") -> Path:
    """Online backup (writers keep working), then verify the copy and write a hash manifest. Prunes old ones."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o700)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = dest / f"{name}-{stamp}.db"
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")        # a backup is a single self-contained file (no -wal/-shm next to it)
    finally:
        dst.close()
        src.close()
    try:
        facts = _check(out)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    os.chmod(out, 0o600)
    manifest = {**facts, "sha256": _sha(out), "bytes": out.stat().st_size, "created_at": stamp, "source": Path(db_path).name}
    (out.with_suffix(".json")).write_text(json.dumps(manifest, indent=1))
    os.chmod(out.with_suffix(".json"), 0o600)
    if keep and keep > 0:
        olds = sorted(dest.glob(f"{name}-*.db"))[:-keep]
        for o in olds:
            o.unlink()
            o.with_suffix(".json").unlink(missing_ok=True)
    return out


def verify(backup_file: str | Path) -> dict:
    """Manifest hash + database checks. Raises BackupError on any mismatch."""
    f = Path(backup_file)
    m = f.with_suffix(".json")
    if not m.exists():
        raise BackupError("manifest missing")
    man = json.loads(m.read_text())
    if _sha(f) != man["sha256"]:
        raise BackupError("hash mismatch (backup corrupted)")
    facts = _check(f)
    if (facts["schema"], facts["rev"]) != (man["schema"], man["rev"]):
        raise BackupError("manifest does not match database")
    return {**man, **facts}


def restore(backup_file: str | Path, target_db: str | Path, *, new_epoch: bool = True) -> dict:
    """Verify first, then replace the target atomically. A new epoch makes clients notice the restore (A04).

    Refuses a backup written by a newer schema. Keeps the replaced database as `<target>.before-restore`.
    """
    facts = verify(backup_file)
    if facts["schema"] > store.SCHEMA_VERSION:
        raise BackupError("backup schema is newer than this TollGate")
    target = Path(target_db)
    tmp = target.with_name(target.name + ".restoring")
    shutil.copyfile(backup_file, tmp)
    db = sqlite3.connect(tmp)
    try:
        if new_epoch:
            db.execute("UPDATE schema_info SET v=? WHERE k='epoch'", (store._new_epoch(),))
            db.commit()
        db.execute("PRAGMA journal_mode=DELETE")
    finally:
        db.close()
    os.chmod(tmp, 0o600)
    if target.exists():
        os.replace(target, target.with_name(target.name + ".before-restore"))
    for ext in ("-wal", "-shm"):                                    # stale WAL files of the replaced database must not survive
        target.with_name(target.name + ext).unlink(missing_ok=True)
    os.replace(tmp, target)
    return _check(target)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tollgate-backup")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("db"); b.add_argument("dest"); b.add_argument("--keep", type=int, default=14)
    v = sub.add_parser("verify"); v.add_argument("file")
    r = sub.add_parser("restore"); r.add_argument("file"); r.add_argument("target")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "backup":
            print(backup(a.db, a.dest, keep=a.keep))
        elif a.cmd == "verify":
            print(json.dumps(verify(a.file)))
        else:
            print(json.dumps(restore(a.file, a.target)))
    except BackupError as e:
        print("error:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

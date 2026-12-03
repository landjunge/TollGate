"""S06: backup, verified restore, retention, migrations. Local files only."""
import sqlite3
import threading
from pathlib import Path

import pytest

from tollgate import providerdb as P
from tollgate.providerdb import backup as B, importer as I, migrations as M, sync

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"
Q = "SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6"


@pytest.fixture
def srv(tmp_path):
    d = P.connect(tmp_path / "provider.db", server=True)
    I.import_dataset(d, I.load_files(DATA))
    return d, tmp_path


def rows(db):
    return [tuple(r) for r in db.execute(Q)]


def test_backup_verify_restore_roundtrip_equal(srv):
    d, tmp = srv
    f = B.backup(tmp / "provider.db", tmp / "bk")
    m = B.verify(f)
    assert m["rev"] == 1 and m["schema"] == 1 and (f.stat().st_mode & 0o077) == 0 and ((tmp / "bk").stat().st_mode & 0o077) == 0
    before = rows(d)
    P.update_price(d, *tuple(d.execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND variant='' LIMIT 1").fetchone()), "5555")
    d.close()
    facts = B.restore(f, tmp / "provider.db")
    r = P.connect(tmp / "provider.db", server=True)
    assert rows(r) == before and P.current_rev(r) == 1 and facts["rev"] == 1
    assert (tmp / "provider.db.before-restore").exists()


def test_backup_leaves_only_the_db_and_its_manifest(srv):
    _, tmp = srv
    f = B.backup(tmp / "provider.db", tmp / "bk")
    B.verify(f)
    assert sorted(p.suffix for p in (tmp / "bk").iterdir()) == [".db", ".json"]      # no -wal/-shm leftovers (found live on the server)
    assert sqlite3.connect(f).execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_backup_is_consistent_while_writers_run(srv):
    d, tmp = srv
    stop = threading.Event()
    def write():
        w = P.connect(tmp / "provider.db", server=True)
        i = 0
        while not stop.is_set():
            with P.open_revision(w, "hausmeister", f"r{i}"):
                pass
            i += 1
    t = threading.Thread(target=write); t.start()
    try:
        files = [B.backup(tmp / "provider.db", tmp / "bk", keep=0) for _ in range(5)]
    finally:
        stop.set(); t.join()
    for f in files:
        B.verify(f)                                                   # integrity ok, FK ok, manifest matches


def test_corrupted_backup_is_refused_and_target_untouched(srv):
    d, tmp = srv
    f = B.backup(tmp / "provider.db", tmp / "bk")
    data = bytearray(f.read_bytes()); data[len(data) // 2] ^= 0xFF; f.write_bytes(bytes(data))
    with pytest.raises(B.BackupError, match="hash mismatch"):
        B.restore(f, tmp / "provider.db")
    assert P.current_rev(P.connect(tmp / "provider.db", server=True)) == 1 and not (tmp / "provider.db.before-restore").exists()
    f.with_suffix(".json").unlink()
    with pytest.raises(B.BackupError, match="manifest"):
        B.verify(f)


def test_retention_keeps_the_newest(srv):
    _, tmp = srv
    made = [B.backup(tmp / "provider.db", tmp / "bk", keep=3) for _ in range(5)]
    left = sorted((tmp / "bk").glob("provider-*.db"))
    assert left == sorted(made)[-3:] and len(list((tmp / "bk").glob("*.json"))) == 3


def test_restore_changes_epoch_so_clients_resync(srv):
    d, tmp = srv
    client = P.connect(tmp / "c.db")
    online = lambda s, fs, es, pr: sync.server_bundle(d, s, fs, es, pr)  # noqa: E731
    assert sync.client_sync(client, online) == "ok"
    f = B.backup(tmp / "provider.db", tmp / "bk")
    P.update_price(d, *tuple(d.execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND variant='' LIMIT 1").fetchone()), "6")
    assert sync.client_sync(client, online) == "ok"                  # client is now AHEAD of the backup
    d.close()
    B.restore(f, tmp / "provider.db")
    r = P.connect(tmp / "provider.db", server=True)
    online2 = lambda s, fs, es, pr: sync.server_bundle(r, s, fs, es, pr)  # noqa: E731
    assert "epoch_changed" in sync.client_sync(client, online2)
    sync.reset_for_resync(client)
    assert sync.client_sync(client, online2) == "ok" and rows(client) == rows(r)


def test_newer_schema_backup_refused(srv):
    d, tmp = srv
    d.execute("UPDATE schema_info SET v='99' WHERE k='schema_version'")
    f = B.backup(tmp / "provider.db", tmp / "bk")
    with pytest.raises(B.BackupError, match="newer"):
        B.restore(f, tmp / "other.db")


def test_migration_runs_stepwise_and_rolls_back_on_failure(srv):
    d, _ = srv
    def step1(db):
        db.execute("ALTER TABLE provider ADD COLUMN note TEXT")
    def bad(db):
        db.execute("ALTER TABLE provider ADD COLUMN oops TEXT")
        raise RuntimeError("boom")
    reg = {1: step1, 2: bad}
    assert M.pending(d, 2, reg) == [1]
    assert M.migrate(d, 2, reg) == 2 and "note" in [r[1] for r in d.execute("PRAGMA table_info(provider)")]
    with pytest.raises(RuntimeError):
        M.migrate(d, 3, reg)
    assert P.schema_version(d) == 2 and "oops" not in [r[1] for r in d.execute("PRAGMA table_info(provider)")]   # step rolled back, version intact
    with pytest.raises(M.MigrationError, match="no migration"):
        M.migrate(d, 4, reg)
    with pytest.raises(P.SchemaTooNew):
        M.pending(d, 1, reg)
    assert d.execute("PRAGMA foreign_key_check").fetchall() == [] and P.current_rev(d) == 1

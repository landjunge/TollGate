"""A04 as product code: delta sync, offline, failure handling (no network)."""
import copy
from pathlib import Path

import pytest

from tollgate import providerdb as P
from tollgate.providerdb import importer as I, sync

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"
Q = "SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6"


@pytest.fixture
def pair(tmp_path):
    srv = P.connect(tmp_path / "s.db", server=True)
    I.import_dataset(srv, I.load_files(DATA))
    return srv, P.connect(tmp_path / "c.db")


def online(srv):
    return lambda since, fs, es, pr: sync.server_bundle(srv, since, fs, es, pr)


def same(a, b):
    return [tuple(r) for r in a.execute(Q)] == [tuple(r) for r in b.execute(Q)]


def bump(srv, n=1):
    rows = srv.execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND component='input' AND variant='' ORDER BY row_id LIMIT ?", (n,)).fetchall()
    for i, r in enumerate(rows):
        P.update_price(srv, *tuple(r), str(900 + i))


def test_initial_and_incremental_sync(pair):
    srv, c = pair
    assert sync.client_sync(c, online(srv)) == "ok" and same(c, srv)
    bump(srv, 3)
    assert sync.client_sync(c, online(srv)) == "ok" and same(c, srv)
    assert sync.client_sync(c, online(srv)) == "ok"                      # idempotent


def test_offline_keeps_the_copy_and_records_the_error(pair):
    srv, c = pair
    sync.client_sync(c, online(srv))
    before = [tuple(r) for r in c.execute(Q)]
    def down(*a):
        raise ConnectionError("network down")
    assert sync.client_sync(c, down).startswith("failed")
    st = c.execute("SELECT consecutive_failures,last_error,last_ok_at FROM sync_state").fetchone()
    assert st[0] == 1 and "network down" in st[1] and st[2]
    assert [tuple(r) for r in c.execute(Q)] == before                    # still readable, unchanged


def test_corrupt_bundle_rejected(pair):
    srv, c = pair
    def bad(*a):
        b = sync.server_bundle(srv, *a[:3]); b["tables"]["price"][0]["amount"] = "0.0001"; return b
    assert "hash_mismatch" in sync.client_sync(c, bad)
    assert c.execute("SELECT COUNT(*) FROM price").fetchone()[0] == 0


def test_crash_during_apply_rolls_back(pair):
    srv, c = pair
    with pytest.raises(RuntimeError):
        sync.client_apply(c, sync.server_bundle(srv, 0), fail_after_table="price")
    assert c.execute("SELECT COUNT(*) FROM price").fetchone()[0] == 0 and c.execute("SELECT rev FROM sync_state").fetchone()[0] == 0
    assert sync.client_sync(c, online(srv)) == "ok" and same(c, srv)


def test_paged_sync_converges_and_page_boundary_masks_pending_closures(pair):
    srv, c = pair
    bump(srv, 3)
    sync.client_sync(c, online(srv), page_revs=1)
    assert same(c, srv)
    # boundary: bundle stops at rev 2, but a row closed at rev 3 must still look open then
    b = sync.server_bundle(srv, 0, max_revs=2)
    assert all(r["rev_to"] is None or r["rev_to"] <= b["to_rev"] for t in sync.FACT for r in b["tables"][t])
    unmasked = sync.server_bundle(srv, 0, max_revs=2, mask=False)
    assert any(r["rev_to"] and r["rev_to"] > 2 for r in unmasked["tables"]["price"])   # negative control


def test_epoch_change_detected_then_full_resync(pair, tmp_path):
    srv, c = pair
    sync.client_sync(c, online(srv))
    srv.execute("UPDATE schema_info SET v='epoch-restored' WHERE k='epoch'")
    assert "epoch_changed" in sync.client_sync(c, online(srv))
    sync.reset_for_resync(c)
    assert sync.client_sync(c, online(srv)) == "ok" and same(c, srv)


def test_newer_server_schema_refused(pair):
    srv, c = pair
    def newer(*a):
        b = sync.server_bundle(srv, *a[:3]); b["schema"] = 99; b["sha256"] = sync._digest(b); return b
    assert "schema_too_new" in sync.client_sync(c, newer)
    assert c.execute("SELECT COUNT(*) FROM price").fetchone()[0] == 0


def test_bundle_has_no_personal_or_secret_tables(pair):
    srv, _ = pair
    assert set(sync.server_bundle(srv, 0)["tables"]) == {"revision", "provider", "source", "change_log", "source_fetch", "update_event", *sync.FACT}


def test_change_with_fetch_evidence_applies_regardless_of_table_order(pair):
    """Regression (found by the end-to-end chain): change_log.fetch_id points at a source_fetch row that is replicated in the same bundle."""
    srv, c = pair
    sync.client_sync(c, online(srv))
    src = srv.execute("SELECT provider_id,source_id FROM source LIMIT 1").fetchone()
    fid = srv.execute("INSERT INTO source_fetch(provider_id,source_id,retrieved_at,http_status,content_sha256) VALUES(?,?,?,?,?)", (src[0], src[1], "t", 200, "ab" * 32)).lastrowid
    row = srv.execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND variant='' LIMIT 1").fetchone()
    P.update_price(srv, *tuple(row), "4242", fetch_id=fid)
    assert sync.client_sync(c, online(srv)) == "ok" and same(c, srv)
    assert c.execute("SELECT COUNT(*) FROM change_log WHERE fetch_id=?", (fid,)).fetchone()[0] == 1
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []                  # consistent after the transaction


def test_media_units_reach_the_selected_desktop_profile(tmp_path, monkeypatch):
    """Use a temporary server and a desktop copy, never a deployed catalog."""
    import json
    from tollgate.providerdb import client

    schema = json.loads((DATA.parent / "provider-data-schema-v1.json").read_bytes())
    units = schema["$defs"]["money"]["properties"]["unit"]["enum"]
    assert {"hour", "count"} <= set(units)

    records = I.load_files(DATA)
    prices = (row["price"] for record in records for row in record["prices"]
              if row["price"].get("amount") is not None)
    for unit in ("hour", "count"):
        next(prices)["unit"] = unit

    profile = tmp_path / "desktop"
    monkeypatch.setenv("TOLLGATE_HOME", str(profile))
    assert client.local_db_path() == profile / "User/provider.db"
    srv = P.connect(tmp_path / "provider.db", server=True)
    replica = client.open_local()
    try:
        I.import_dataset(srv, records)
        assert sync.client_sync(replica, online(srv)) == "ok"
        assert same(replica, srv)
        found = replica.execute("SELECT DISTINCT unit FROM v_price WHERE unit IN ('hour','count')")
        assert {row[0] for row in found} == {"hour", "count"}
        assert not (profile / "User/accounting.db").exists()
        assert not (profile / "User/keys_usage.json").exists()
    finally:
        replica.close()
        srv.close()

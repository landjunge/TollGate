"""S02: provider tariff database (schema, revisions, history, constraints). Local files only."""
import sqlite3
import threading

import pytest

from tollgate import providerdb as P


@pytest.fixture
def db(tmp_path):
    d = P.connect(tmp_path / "server.db", server=True)
    with P.open_revision(d, "import", "seed") as rev:
        d.execute("INSERT INTO provider VALUES('acme','api',?)", (rev,))
        for comp, amt, st in (("input", "1.5", "official"), ("output", None, "unknown")):
            d.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,source_ids,rev_from,data) "
                      "VALUES('acme','m1',?,'','',?,'USD','1M_tokens',?,'[]',?,?)", (comp, amt, st, rev, '{"price":{"amount":%s}}' % (f'"{amt}"' if amt else "null")))
    return d


def test_file_db_uses_wal_and_foreign_keys(db):
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert P.schema_version(db) == P.SCHEMA_VERSION
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_one_open_row_per_price_key(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,source_ids,rev_from,data) "
                   "VALUES('acme','m1','input','','','2','USD','1M_tokens','official','[]',1,'{}')")
    # a different variant of the same key is a different price
    db.execute("INSERT INTO price(provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,source_ids,rev_from,data) "
               "VALUES('acme','m1','input','','fast','3','USD','1M_tokens','official','[]',1,'{}')")


def test_unknown_means_null_and_status_is_closed_set(db):
    for amount, status in (("1", "unknown"), (None, "official"), ("1", "estimated")):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO price(provider_id,model_id,component,amount,currency,unit,status,source_ids,rev_from,data) "
                       "VALUES('acme','m2','input',?,'USD','1M_tokens',?,'[]',1,'{}')", (amount, status))


def test_update_price_is_one_revision_with_history(db):
    r0 = P.current_rev(db)
    rev = P.update_price(db, "acme", "m1", "input", "2.5", reason="price change")
    assert rev == r0 + 1 and P.current_rev(db) == rev
    assert db.execute("SELECT amount FROM v_price WHERE model_id='m1' AND component='input'").fetchone()[0] == "2.5"
    assert P.price_as_of(db, "acme", "m1", "input", r0) == "1.5" and P.price_as_of(db, "acme", "m1", "input", rev) == "2.5"
    assert P.delta(db, r0) == [(rev, "price", "acme|m1|input|", "update")] and P.delta(db, rev) == []


def test_unchanged_amount_creates_no_revision(db):
    r0 = P.current_rev(db)
    assert P.update_price(db, "acme", "m1", "input", "1.5") is None
    assert P.current_rev(db) == r0


def test_unknown_price_can_be_recorded_and_resolved(db):
    P.update_price(db, "acme", "m1", "input", None)
    row = db.execute("SELECT amount,status FROM v_price WHERE component='input'").fetchone()
    assert (row[0], row[1]) == (None, "unknown")
    P.update_price(db, "acme", "m1", "input", "4")
    assert db.execute("SELECT status FROM v_price WHERE component='input'").fetchone()[0] == "official"


def test_failed_batch_leaves_no_trace(db):
    r0, n_log = P.current_rev(db), db.execute("SELECT COUNT(*) FROM change_log").fetchone()[0]
    with pytest.raises(RuntimeError):
        with P.open_revision(db, "hausmeister", "boom") as rev:
            db.execute("UPDATE price SET rev_to=? WHERE component='input'", (rev,))
            raise RuntimeError("crash mid-batch")
    assert P.current_rev(db) == r0 and db.execute("SELECT COUNT(*) FROM change_log").fetchone()[0] == n_log
    assert db.execute("SELECT COUNT(*) FROM v_price").fetchone()[0] == 2        # rows still open


def test_history_is_append_only_on_server_but_not_on_client(db, tmp_path):
    P.update_price(db, "acme", "m1", "input", "9")
    for sql in ("UPDATE change_log SET op='insert'", "DELETE FROM change_log", "DELETE FROM revision", "UPDATE revision SET reason='x'"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            db.execute(sql)
    client = P.connect(tmp_path / "client.db")                                  # negative control: client copy may be rewritten by a resync
    client.execute("INSERT INTO revision(rev_id,created_at,actor,reason) VALUES(1,'t','a','r')")
    client.execute("UPDATE revision SET reason='x'")


def test_newer_schema_is_refused_and_untouched(tmp_path):
    path = tmp_path / "x.db"
    d = P.connect(path)
    d.execute("UPDATE schema_info SET v='99' WHERE k='schema_version'")
    d.close()
    with pytest.raises(P.SchemaTooNew):
        P.connect(path)
    assert sqlite3.connect(path).execute("SELECT v FROM schema_info WHERE k='schema_version'").fetchone()[0] == "99"


def test_reader_sees_consistent_state_during_write(db, tmp_path):
    reader = P.connect(tmp_path / "server.db", server=True)
    before = reader.execute("SELECT amount FROM v_price WHERE component='input'").fetchone()[0]
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO revision(rev_id,created_at,actor,reason) VALUES(?,?,?,?)", (P.current_rev(db) + 1, "t", "a", "pending"))
    assert reader.execute("SELECT amount FROM v_price WHERE component='input'").fetchone()[0] == before
    assert P.current_rev(reader) == P.current_rev(db) - 1                       # uncommitted revision invisible (WAL)
    db.execute("ROLLBACK")


def test_concurrent_writers_serialise_without_lost_update(tmp_path):
    path = tmp_path / "c.db"
    d = P.connect(path, server=True)
    with P.open_revision(d, "import", "seed") as rev:
        d.execute("INSERT INTO provider VALUES('acme','api',?)", (rev,))
    errs = []

    def work(i):
        try:
            c = P.connect(path, server=True)
            for j in range(10):
                with P.open_revision(c, f"w{i}", f"r{j}"):
                    pass
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errs
    revs = [r[0] for r in d.execute("SELECT rev_id FROM revision ORDER BY rev_id")]
    assert revs == list(range(1, 42))                                           # seed + 40, contiguous, no duplicates


def test_concurrent_first_open_creates_the_schema_exactly_once(tmp_path):
    path, errs = tmp_path / "race.db", []

    def work():
        try:
            P.connect(path, server=True).close()
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errs
    assert P.schema_version(P.connect(path, server=True)) == P.SCHEMA_VERSION

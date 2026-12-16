"""Offline K07 receipts. No server, provider database, credentials or user paths."""
import ast
import sqlite3
from pathlib import Path

import pytest
from pydantic import BaseModel, Field, ValidationError

from tollgate import accounting
from tollgate.accounting import kiros, usage

WORK = "tw-" + "0a" * 16
OTHER = "tw-" + "b" * 32
BASE = dict(task_id="task-17", provider="synthetic", model="fixture", success=True,
            evidence_ref="receipt:attempt-1", reported_microusd=71)


def report(db, **changes):
    # Reported cost takes precedence. The sentinel cannot serve provider queries.
    return kiros.report_outcome(db, object(), {**BASE, **changes})


def snapshot(db):
    return [tuple(row) for row in db.execute("SELECT * FROM usage_event ORDER BY event_id")]


@pytest.fixture
def db(tmp_path):
    connection = accounting.connect(tmp_path / "synthetic.db")
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture(scope="module")
def body():
    # Load only the production request model, without importing the server.
    path = Path(kiros.__file__).parents[1] / "server_v1.py"
    node = next(n for n in ast.parse(path.read_text()).body
                if isinstance(n, ast.ClassDef) and n.name == "KirosOutcomeBody")
    namespace = {"BaseModel": BaseModel, "Field": Field, "__name__": __name__}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[node.name]


def test_old_receipt_stays_unbound(db, body):
    assert body(**BASE).work_id is None
    original = report(db)
    before = snapshot(db)
    assert "work_id" not in original and original["cost_microusd"] == 71
    duplicate = dict(contract=kiros.CONTRACT, event_id=original["event_id"], duplicate=True)
    assert report(db, work_id=None) == duplicate
    assert report(db, work_id=WORK) == dict(duplicate, work_id_status="unbound")
    report(db, work_id=OTHER, evidence_ref="other")
    assert report(db, work_id=WORK) == dict(duplicate, work_id_status="unbound")
    assert snapshot(db)[:1] == before
    assert db.execute("SELECT count(*) FROM kiros_work_origin").fetchone()[0] == 1


@pytest.mark.parametrize("invalid", ["", WORK.upper(), WORK[:-1], WORK+"0", WORK+"\n",
                                      " "+WORK, "tw-"+"g"*32, True, 123, WORK.encode()])
def test_invalid_origin_fails_before_booking(db, body, invalid):
    with pytest.raises(ValidationError):
        body(**BASE, work_id=invalid)
    with pytest.raises(usage.UsageError):
        report(db, work_id=invalid)
    assert snapshot(db) == []


def test_lost_reply_restart_and_conflict(tmp_path, body):
    path = tmp_path / "restart.db"
    db = accounting.connect(path)
    try:
        kiros.report_outcome(db, object(), body(**BASE, work_id=WORK).model_dump())
        # Drop the response. Only the original receipt survives across connections.
        before = snapshot(db)
    finally:
        db.close()
    db = accounting.connect(path)
    try:
        retry = report(db, work_id=WORK, reported_microusd=999)
        assert retry["duplicate"] and retry["work_id"] == WORK
        conflict = report(db, work_id=OTHER)
        assert conflict["duplicate"] and conflict["work_id_status"] == "conflict"
        assert "work_id" not in conflict and WORK not in str(conflict)
        legacy = report(db)
        assert legacy["duplicate"] and "work_id" not in legacy
        assert retry["event_id"] == conflict["event_id"] == legacy["event_id"] == before[0][0]
        with pytest.raises(usage.UsageError, match="different outcome"):
            report(db, work_id=WORK, success=False)
        assert snapshot(db) == before
        assert db.execute("SELECT work_id FROM kiros_work_origin").fetchone()[0] == WORK
        assert db.execute("SELECT sum(cost_microusd) FROM usage_event").fetchone()[0] == 71
    finally:
        db.close()


def test_separate_attempts_keep_evidence_and_price(db):
    one = report(db, work_id=WORK)
    two = report(db, work_id=WORK, evidence_ref="receipt:attempt-2")
    assert one["work_id"] == two["work_id"] == WORK
    assert not one["duplicate"] and not two["duplicate"]
    assert one["event_id"] != two["event_id"]
    rows = db.execute("SELECT task_id,evidence_ref,cost_microusd,work_id FROM usage_event "
                      "JOIN kiros_work_origin USING(event_id) ORDER BY event_id")
    assert [tuple(r) for r in rows] == [
        ("task-17", f"receipt:attempt-{n}", 71, WORK) for n in (1, 2)
    ]
    with pytest.raises(usage.UsageError, match="missing task_id"):
        kiros.report_outcome(db, None, {"work_id": WORK})
    assert len(snapshot(db)) == 2


@pytest.mark.parametrize("nested", [False, True])
def test_origin_failure_is_atomic(db, nested):
    report(db, work_id=WORK)
    db.execute("CREATE TRIGGER reject_origin BEFORE INSERT ON kiros_work_origin "
               "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    if nested:
        db.execute("BEGIN")
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic failure"):
        report(db, work_id=OTHER, evidence_ref="receipt:attempt-2")
    assert db.in_transaction is nested and snapshot(db) == before
    assert db.execute("SELECT count(*) FROM kiros_work_origin").fetchone()[0] == 1


def test_racing_origins_do_not_split_one_receipt(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "concurrent.db"
    accounting.connect(path).close()
    ready = Barrier(2, timeout=10)

    def attempt(work):
        conn = accounting.connect(path)
        try:
            ready.wait()
            return report(conn, work_id=work)
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = sorted(pool.map(attempt, (WORK, OTHER)), key=lambda r: r["duplicate"])
    assert not first["duplicate"] and retry["duplicate"]
    assert first["event_id"] == retry["event_id"] and retry["work_id_status"] == "conflict"
    conn = accounting.connect(path)
    try:
        assert len(snapshot(conn)) == 1
        assert conn.execute("SELECT work_id FROM kiros_work_origin").fetchone()[0] == first["work_id"]
    finally:
        conn.close()

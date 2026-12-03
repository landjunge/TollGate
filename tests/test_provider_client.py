"""T01/T02: local copy, authenticated sync over real loopback HTTP, offline operation, age display."""
import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from tollgate import providerdb as P
from tollgate.providerdb import client as C, importer as I, security as S, server

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOLLGATE_HOME", str(home))
    monkeypatch.delenv("TOLLGATE_SYNC_TOKEN", raising=False)
    from tollgate.app_config import load_config
    load_config(force=True, root=home)
    sdir = tmp_path / "srv"
    app = server.create_app(sdir)
    srv = P.connect(sdir / "provider.db", server=True)
    I.import_dataset(srv, I.load_files(DATA))
    token = S.add_principal(app.state.auth, "client-1", "reader")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    u = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=u.run, daemon=True); t.start()
    for _ in range(100):
        if u.started:
            break
        time.sleep(0.05)
    tf = tmp_path / "tok"; tf.write_text(token); os.chmod(tf, 0o600)
    cfgdir = home / "User"; cfgdir.mkdir(parents=True, exist_ok=True)
    cfg = {"enabled": True, "server_url": f"http://127.0.0.1:{port}", "token_file": str(tf), "sync_on_start": True, "times_per_day": 3}
    (cfgdir / C.CONFIG_NAME).write_text(json.dumps(cfg))
    yield {"srv": srv, "server": u, "thread": t, "cfg": cfg, "cfgfile": cfgdir / C.CONFIG_NAME, "tf": tf, "home": home}
    u.should_exit = True; t.join(timeout=5)


def prices(db):
    return [tuple(r) for r in db.execute("SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6")]


def test_sync_over_real_http_fills_the_local_copy(env):
    assert not C.status()["synced"] and C.status()["stale_warning"]
    st = C.sync_once()
    assert st["synced"] and st["rev"] == 1 and st["prices"] == 451 and st["models"] == 135 and st["last_error"] is None and not st["stale_warning"] and st["age_s"] < 60
    assert prices(C.open_local()) == prices(env["srv"])


def test_incremental_sync_picks_up_new_revisions_and_events(env):
    C.sync_once()
    row = env["srv"].execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND variant='' LIMIT 1").fetchone()
    P.update_price(env["srv"], *tuple(row), "321")
    env["srv"].execute("INSERT INTO update_event(level,kind,message,created_at) VALUES('change','price_changed','x','t')")
    st = C.sync_once()
    assert st["rev"] == 2 and prices(C.open_local()) == prices(env["srv"])
    assert C.open_local().execute("SELECT COUNT(*) FROM update_event").fetchone()[0] == 1


def test_offline_server_down_keeps_the_copy_readable_and_records_the_error(env):
    C.sync_once()
    before = prices(C.open_local())
    env["server"].should_exit = True; env["thread"].join(timeout=5)
    st = C.sync_once()
    assert st["consecutive_failures"] == 1 and "unreachable" in st["last_error"] and st["synced"] and st["prices"] == 451
    assert prices(C.open_local()) == before
    st = C.sync_once()
    assert st["consecutive_failures"] == 2


def test_age_warning_is_information_only(env):
    C.sync_once()
    db = C.open_local()
    old = "2020-01-01T00:00:00+00:00"
    db.execute("UPDATE sync_state SET last_ok_at=?", (old,)); db.close()
    st = C.status()
    assert st["stale_warning"] and st["age_s"] > 7 * 86400 and st["prices"] == 451          # warned, data still served


def test_wrong_token_and_bad_token_file_are_recorded_not_raised(env, tmp_path):
    env["tf"].write_text("client-1:wrong")
    st = C.sync_once()
    assert "HTTP 403" in st["last_error"] and not st["synced"]
    os.chmod(env["tf"], 0o644)
    st = C.sync_once()
    assert "chmod 600" in st["last_error"]
    os.chmod(env["tf"], 0o600)


def test_plain_http_to_a_remote_host_is_refused(env):
    cfg = dict(env["cfg"], server_url="http://example.com")
    env["cfgfile"].write_text(json.dumps(cfg))
    assert "https" in C.sync_once()["last_error"]
    env["cfgfile"].write_text(json.dumps(dict(cfg, server_url="https://example.com")))
    assert C._check_url("https://example.com/") == "https://example.com"


def test_server_restore_is_healed_automatically(env):
    C.sync_once()
    env["srv"].execute("UPDATE schema_info SET v='epoch-restored' WHERE k='epoch'")
    row = env["srv"].execute("SELECT provider_id,model_id,component FROM v_price WHERE status='official' AND variant='' LIMIT 1").fetchone()
    P.update_price(env["srv"], *tuple(row), "55")
    st = C.sync_once()
    assert st["epoch"] == "epoch-restored" and st["last_error"] is None and prices(C.open_local()) == prices(env["srv"])


def test_token_never_lands_in_the_local_copy_or_config(env):
    C.sync_once()
    token = env["tf"].read_text().split(":", 1)[1]
    blob = "\n".join(C.open_local().iterdump()) + env["cfgfile"].read_text()
    assert token not in blob and "client-1:" not in blob


def test_autosync_runs_at_start_when_enabled_and_not_otherwise(env):
    a = C.AutoSync()
    assert a.start()
    for _ in range(100):
        if C.status()["synced"]:
            break
        time.sleep(0.1)
    a.stop()
    assert C.status()["synced"]
    env["cfgfile"].write_text(json.dumps(dict(env["cfg"], enabled=False)))
    assert C.AutoSync().start() is False


def test_tollgate_routes_serve_the_local_copy_and_manual_sync(env):
    from tollgate.server_v1 import app
    cl = TestClient(app)
    assert cl.get("/v1/provider-data/status").json()["synced"] is False
    out = cl.post("/v1/provider-data/sync").json()
    assert out["synced"] and out["prices"] == 451
    assert len(cl.get("/v1/provider-data/prices", params={"provider": "openrouter"}).json()) > 0
    assert len(cl.get("/v1/provider-data/models").json()) == 135
    env["server"].should_exit = True; env["thread"].join(timeout=5)
    assert len(cl.get("/v1/provider-data/models").json()) == 135                              # server gone: still served
    again = cl.post("/v1/provider-data/sync").json()
    assert again["consecutive_failures"] == 1 and again["prices"] == 451

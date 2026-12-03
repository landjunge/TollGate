"""S07: operating status, warnings, log hygiene."""
import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate import providerdb as P
from tollgate.providerdb import backup as B, importer as I, ops, security as S, server

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def env(tmp_path):
    d = tmp_path / "data"
    app = server.create_app(d, tmp_path / "backups")
    c = P.connect(d / "provider.db", server=True)
    I.import_dataset(c, I.load_files(DATA))
    t = {r: S.add_principal(app.state.auth, f"{r}-1", r) for r in ("reader", "operator")}
    return app, TestClient(app), t, c, tmp_path


def H(t):
    return {"Authorization": f"Bearer {t}"}


def test_status_needs_operator_and_reports_resources(env):
    _, cl, t, c, tmp = env
    assert cl.get("/v1/admin/status").status_code == 401
    assert cl.get("/v1/admin/status", headers=H(t["reader"])).status_code == 403
    s = cl.get("/v1/admin/status", headers=H(t["operator"])).json()
    assert s["rev"] == 1 and s["schema"] == 1 and s["db_bytes"] > 100_000 and s["rss_kb"] > 0 and s["disk_free_bytes"] > 0 and s["uptime_s"] >= 0
    assert "no_recent_backup" in s["warnings"] and s["last_backup_age_s"] is None


def test_backup_clears_the_warning_and_held_changes_raise_one(env):
    _, cl, t, c, tmp = env
    B.backup(tmp / "data" / "provider.db", tmp / "backups")
    c.execute("INSERT INTO update_run(started_at,trigger,provider_id,source_id,outcome) VALUES('t','manual','openrouter','x','held')")
    c.execute("INSERT INTO held_change(run_id,table_name,row_key,new_data,reason) VALUES(1,'price','k','{}','r')")
    s = cl.get("/v1/admin/status", headers=H(t["operator"])).json()
    assert "no_recent_backup" not in s["warnings"] and "held_changes_waiting" in s["warnings"] and s["held_changes"] == 1
    assert s["last_backup_age_s"] is not None and s["last_backup_age_s"] < 60


def test_stale_source_and_low_disk_warn_but_never_block(env, monkeypatch):
    _, cl, t, c, tmp = env
    c.execute("INSERT INTO source_health(provider_id,source_id,stale,consecutive_failures) VALUES('brave','x',1,3)")
    monkeypatch.setattr(ops, "DISK_FREE_WARN", 1.1)                      # force the disk warning
    s = cl.get("/v1/admin/status", headers=H(t["operator"])).json()
    assert {"stale_sources", "disk_low"} <= set(s["warnings"]) and s["ok"] is True
    assert cl.get("/v1/providers", headers=H(t["reader"])).status_code == 200      # warnings never stop service


def test_log_redaction_masks_credentials(caplog):
    lg = logging.getLogger("tg-test")
    h = logging.StreamHandler(); h.addFilter(ops.RedactFilter()); lg.addHandler(h)
    import io
    buf = io.StringIO(); h.setStream(buf); lg.setLevel(logging.INFO)
    lg.info("upstream said Authorization: Bearer sk-abcdefghijklmnop1234 for %s", "x")
    out = buf.getvalue()
    assert "sk-abcdefghijklmnop1234" not in out and "REDACTED" in out
    lg.removeHandler(h)


def test_bootstrap_token_goes_to_a_0600_file_not_stdout(tmp_path, capsys, monkeypatch):
    import uvicorn
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    tf = tmp_path / "tok"
    server.main(["--data-dir", str(tmp_path / "d"), "--bootstrap-admin", "root", "--token-file", str(tf)])
    tok = tf.read_text().strip()
    assert tok.startswith("root:") and (tf.stat().st_mode & 0o077) == 0 and tok not in capsys.readouterr().out
    server.main(["--data-dir", str(tmp_path / "d"), "--bootstrap-admin", "root2", "--token-file", str(tmp_path / "tok2")])
    assert not (tmp_path / "tok2").exists()                              # only created while no principal exists

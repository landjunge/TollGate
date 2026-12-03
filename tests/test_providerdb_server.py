"""S04/S05: server API + authentication/authorization. TestClient only: no network, no real keys."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate import providerdb as P
from tollgate.providerdb import importer as I, security as S, server, sync

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def env(tmp_path):
    d = tmp_path / "srv"
    app = server.create_app(d)
    c = P.connect(d / "provider.db", server=True)
    I.import_dataset(c, I.load_files(DATA))
    toks = {r: S.add_principal(app.state.auth, f"{r}-1", r) for r in ("reader", "operator", "admin")}
    return app, TestClient(app), toks, c


def H(t):
    return {"Authorization": f"Bearer {t}"}


def test_health_is_open_everything_else_denies_without_token(env):
    app, cl, toks, _ = env
    assert cl.get("/v1/health").json() == {"ok": True, "schema": 1}
    routes = [(r.path, m) for r in app.routes if hasattr(r, "methods") for m in r.methods if r.path.startswith("/v1/") and r.path != "/v1/health"]
    assert len(routes) >= 9
    for path, method in routes:
        url = path.replace("{held_id}", "1").replace("{pid}", "x")
        r = cl.request(method, url)
        assert r.status_code == 401, (method, path)                     # deny by default, every route
        assert cl.request(method, url, headers=H("reader-1:wrong")).status_code == 403


def test_no_public_schema_browser(env):
    _, cl, _, _ = env
    assert all(cl.get(p).status_code == 404 for p in ("/docs", "/redoc", "/openapi.json"))


def test_roles_are_enforced(env):
    _, cl, t, _ = env
    assert cl.get("/v1/providers", headers=H(t["reader"])).status_code == 200
    assert cl.get("/v1/held", headers=H(t["reader"])).status_code == 403
    assert cl.post("/v1/held/1/release", headers=H(t["reader"])).status_code == 403
    assert cl.post("/v1/admin/principals", json={"id": "x", "role": "reader"}, headers=H(t["operator"])).status_code == 403
    assert cl.get("/v1/held", headers=H(t["operator"])).status_code == 200


def test_end_to_end_sync_over_http_matches_server(env, tmp_path):
    _, cl, t, srv = env
    client = P.connect(tmp_path / "client.db")
    def fetch(since, fs, es, pr):
        r = cl.get("/v1/sync/bundle", params={"since": since, "fetch_since": fs, "event_since": es, **({"max_revs": pr} if pr else {})}, headers=H(t["reader"]))
        assert r.status_code == 200
        return r.json()
    assert sync.client_sync(client, fetch) == "ok"
    q = "SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6"
    assert [tuple(r) for r in client.execute(q)] == [tuple(r) for r in srv.execute(q)]
    P.update_price(srv, *[srv.execute("SELECT provider_id,model_id,component,amount FROM v_price WHERE status='official' AND component='input' LIMIT 1").fetchone()[i] for i in range(3)], "777.5")
    assert sync.client_sync(client, fetch) == "ok"
    assert [tuple(r) for r in client.execute(q)] == [tuple(r) for r in srv.execute(q)]
    assert any(r["amount"] == "777.5" for r in client.execute(q))


def _held_row(srv, amount):
    prov, model, comp, old = srv.execute("SELECT provider_id,model_id,component,amount FROM v_price WHERE status='official' AND component='input' AND variant='' LIMIT 1").fetchone()
    srv.execute("INSERT INTO update_run(started_at,trigger,provider_id,source_id,outcome) VALUES('t','manual',?,'x','held')", (prov,))
    run = srv.execute("SELECT MAX(run_id) FROM update_run").fetchone()[0]
    srv.execute("INSERT INTO held_change(run_id,table_name,row_key,new_data,reason) VALUES(?,?,?,?,?)", (run, "price", f"{prov}|{model}|{comp}|", json.dumps({"amount": amount, "old": old}), "implausible"))
    return srv.execute("SELECT MAX(held_id) FROM held_change").fetchone()[0], (prov, model, comp, old)


def test_operator_releases_held_change_with_actor_and_history(env):
    _, cl, t, srv = env
    hid, (prov, model, comp, old) = _held_row(srv, "424242")
    r0 = P.current_rev(srv)
    assert cl.post(f"/v1/held/{hid}/release", headers=H(t["operator"])).json()["rev"] == r0 + 1
    assert srv.execute("SELECT amount FROM v_price WHERE provider_id=? AND model_id=? AND component=? AND variant=''", (prov, model, comp)).fetchone()[0] == "424242"
    assert srv.execute("SELECT actor FROM revision WHERE rev_id=?", (r0 + 1,)).fetchone()[0] == "manual:operator-1"
    assert srv.execute("SELECT COUNT(*) FROM update_event WHERE kind='held_released' AND message LIKE '%operator-1%'").fetchone()[0] == 1
    assert cl.post(f"/v1/held/{hid}/release", headers=H(t["operator"])).status_code == 404       # not twice


def test_stale_held_change_is_refused(env):
    _, cl, t, srv = env
    hid, (prov, model, comp, old) = _held_row(srv, "424242")
    P.update_price(srv, prov, model, comp, "31337")                    # data moved on since the hold
    assert cl.post(f"/v1/held/{hid}/release", headers=H(t["operator"])).status_code == 409
    assert srv.execute("SELECT state FROM held_change WHERE held_id=?", (hid,)).fetchone()[0] == "held"
    assert cl.post(f"/v1/held/{hid}/reject", headers=H(t["operator"])).status_code == 200


def test_admin_creates_and_revokes_principals_immediately(env):
    _, cl, t, _ = env
    r = cl.post("/v1/admin/principals", json={"id": "mac", "role": "reader"}, headers=H(t["admin"])).json()
    assert cl.get("/v1/providers", headers=H(r["token"])).status_code == 200
    assert cl.post("/v1/admin/principals/mac/revoke", headers=H(t["admin"])).status_code == 200
    assert cl.get("/v1/providers", headers=H(r["token"])).status_code == 403
    assert cl.post("/v1/admin/principals", json={"id": "bad:id", "role": "reader"}, headers=H(t["admin"])).status_code == 422
    assert cl.post("/v1/admin/principals", json={"id": "z", "role": "god"}, headers=H(t["admin"])).status_code == 422


def test_no_secret_in_responses_audit_or_databases(env, tmp_path):
    app, cl, t, srv = env
    bodies = [cl.get(p, headers=H(t["reader"])).text for p in ("/v1/providers", "/v1/prices", "/v1/changes", "/v1/events", "/v1/sync/bundle")]
    cl.get("/v1/providers", headers=H("reader-1:wrong"))
    secrets_ = [x.split(":", 1)[1] for x in t.values()]
    hashes = [r[0] for r in app.state.auth.execute("SELECT hash FROM principal")]
    blob = "\n".join(bodies) + "\n".join(srv.iterdump())
    assert not any(s in blob or h in blob for s in secrets_ for h in hashes)
    audit = "\n".join(str(tuple(r)) for r in app.state.auth.execute("SELECT * FROM audit"))
    assert "wrong" not in audit and not any(s in audit for s in secrets_) and "reader-1" in audit
    assert any(s in "x " + t["reader"] for s in secrets_)                # control: the scan can find a token
    assert (tmp_path / "srv" / "auth.db").stat().st_mode & 0o077 == 0

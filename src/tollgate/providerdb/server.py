"""TollGate provider-data server API (S04/S05). Public tariff data only; every route except /v1/health needs a token.

Run: python -m tollgate.providerdb.server --data-dir DIR [--host H] [--port P]
Files in DIR: provider.db (tariff data, synced) and auth.db (principals + audit, never synced).
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request

from tollgate.providerdb import held, ops, security, store, sync
from tollgate.redact import redact_secrets


def create_app(data_dir: str | Path, backup_dir: str | Path | None = None) -> FastAPI:
    d = Path(data_dir)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = d / "provider.db"
    store.connect(path, server=True).close()                      # create / check schema once
    app = FastAPI(title="TollGate provider data", docs_url=None, redoc_url=None, openapi_url=None)  # no public schema browser
    auth_db = security.open_auth(d / "auth.db")
    app.state.auth = auth_db
    auth_lock = threading.Lock()                                    # one shared auth connection

    def db():                                                       # one connection per request (WAL: readers never block)
        c = store.connect(path, server=True)
        try:
            yield c
        finally:
            c.close()

    def need(action: str):
        def dep(request: Request, authorization: str | None = Header(default=None)):
            token = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None
            try:
                with auth_lock:
                    return security.authorize(auth_db, token, action, f"{request.method} {request.url.path}")
            except security.Denied:
                raise HTTPException(status_code=401 if token is None else 403, detail="denied") from None
        return dep

    @app.get("/v1/health")
    def health(c=Depends(db)):
        return {"ok": True, "schema": store.schema_version(c)}

    @app.get("/v1/admin/status")
    def status(_p=Depends(need("status.read")), c=Depends(db)):
        return ops.snapshot(d, c, backup_dir)

    @app.get("/v1/sync/bundle")
    def bundle(since: int = Query(0, ge=0), fetch_since: int = Query(0, ge=0), event_since: int = Query(0, ge=0),
               max_revs: int | None = Query(None, ge=1), _p=Depends(need("sync.read")), c=Depends(db)):
        return sync.server_bundle(c, since, fetch_since, event_since, max_revs)

    @app.get("/v1/providers")
    def providers(_p=Depends(need("data.read")), c=Depends(db)):
        return [{"provider_id": r["provider_id"], "models": r["m"], "prices": r["p"]} for r in c.execute(
            "SELECT pr.provider_id, (SELECT COUNT(*) FROM v_model m WHERE m.provider_id=pr.provider_id) m, "
            "(SELECT COUNT(*) FROM v_price p WHERE p.provider_id=pr.provider_id) p FROM provider pr ORDER BY 1")]

    @app.get("/v1/prices")
    def prices(provider: str | None = None, model: str | None = None, component: str | None = None,
               _p=Depends(need("data.read")), c=Depends(db)):
        q, a = "SELECT provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,checked_at,rev_from FROM v_price WHERE 1=1", []
        for col, v in (("provider_id", provider), ("model_id", model), ("component", component)):
            if v is not None:
                q += f" AND {col}=?"
                a.append(v)
        return [dict(r) for r in c.execute(q + " ORDER BY 1,2,3,5", a)]

    @app.get("/v1/changes")
    def changes(since: int = Query(0, ge=0), _p=Depends(need("data.read")), c=Depends(db)):
        return {"rev": store.current_rev(c), "changes": [list(r) for r in store.delta(c, since)]}

    @app.get("/v1/events")
    def events(since: int = Query(0, ge=0), _p=Depends(need("data.read")), c=Depends(db)):
        return [dict(r) for r in c.execute("SELECT * FROM update_event WHERE event_id>? ORDER BY event_id", (since,))]

    @app.get("/v1/held")
    def held_list(_p=Depends(need("held.release")), c=Depends(db)):
        return [dict(r) for r in c.execute("SELECT * FROM held_change WHERE state='held' ORDER BY held_id")]

    def _held_action(fn, held_id, p, c):
        try:
            fn(c, held_id, p[0])
        except held.Stale as e:
            raise HTTPException(409, redact_secrets(str(e))) from None
        except store.ProviderDBError as e:
            raise HTTPException(404 if "not held" in str(e) else 422, redact_secrets(str(e))) from None
        return {"ok": True, "rev": store.current_rev(c)}

    @app.post("/v1/held/{held_id}/release")
    def held_release(held_id: int, p=Depends(need("held.release")), c=Depends(db)):
        return _held_action(held.release, held_id, p, c)

    @app.post("/v1/held/{held_id}/reject")
    def held_reject(held_id: int, p=Depends(need("held.reject")), c=Depends(db)):
        return _held_action(held.reject, held_id, p, c)

    @app.post("/v1/admin/principals")
    async def create_principal(request: Request, _p=Depends(need("token.manage"))):
        body = await request.json()
        try:
            with auth_lock:
                token = security.add_principal(auth_db, str(body.get("id", "")), str(body.get("role", "")), str(body.get("label", "")))
        except (ValueError, sqlite3.IntegrityError):
            raise HTTPException(422, "invalid principal") from None
        return {"id": body["id"], "role": body["role"], "token": token}      # shown once

    @app.post("/v1/admin/principals/{pid}/revoke")
    def revoke_principal(pid: str, _p=Depends(need("token.manage"))):
        with auth_lock:
            security.revoke(auth_db, pid)
        return {"ok": True}

    return app


def main(argv=None) -> None:
    import uvicorn
    ap = argparse.ArgumentParser(prog="tollgate-server")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8788)
    ap.add_argument("--backup-dir", default=None, help="where backups live (default: <data-dir>/../backups); used for the status warnings")
    ap.add_argument("--bootstrap-admin", metavar="ID", help="create the first admin principal if none exists")
    ap.add_argument("--token-file", default=None, help="write the bootstrap token to this 0600 file instead of stdout")
    a = ap.parse_args(argv)
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ops.install_log_redaction()
    directory = store.server_directory(a.data_dir, bootstrap=bool(a.bootstrap_admin))
    app = create_app(directory, a.backup_dir)
    if a.bootstrap_admin and not app.state.auth.execute("SELECT 1 FROM principal LIMIT 1").fetchone():
        tok = security.add_principal(app.state.auth, a.bootstrap_admin, "admin")
        if a.token_file:
            fd = os.open(a.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(tok + "\n")
        else:
            print("admin token (shown once):", tok)
    uvicorn.run(app, host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()

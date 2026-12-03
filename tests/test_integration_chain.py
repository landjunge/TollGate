"""T09/G01 (offline part): source -> Hausmeister -> server DB -> HTTP sync -> local copy -> costing -> budget -> reports -> UI routes.

Real components end to end over loopback HTTP; only the external provider source is a recorded fixture (no internet).
"""
import copy
import hashlib
import json
import os
import socket
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from tollgate import accounting as ACC, providerdb as P
from tollgate.accounting import budget as BU, costing as CO, reports as RE, usage as US
from tollgate.hausmeister import pipeline as PL
from tollgate.hausmeister.adapters import REGISTRY
from tollgate.hausmeister.fetch import Raw
from tollgate.providerdb import client as C, importer as I, security as S, server

ROOT = Path(__file__).resolve().parent.parent
FIX = json.loads((ROOT / "tests" / "fixtures" / "openrouter_models_sample.json").read_text())
A = REGISTRY[("openrouter", "or_models_api")]


def raw(doc):
    body = json.dumps(doc, sort_keys=True).encode()
    return Raw(A.url, 200, body, hashlib.sha256(body).hexdigest())


@pytest.fixture
def chain(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOLLGATE_HOME", str(home))
    monkeypatch.delenv("TOLLGATE_SYNC_TOKEN", raising=False)
    from tollgate.app_config import load_config
    load_config(force=True, root=home)
    sdir = tmp_path / "srv"
    app = server.create_app(sdir)
    srv = P.connect(sdir / "provider.db", server=True)
    I.import_dataset(srv, I.load_files(ROOT / "docs" / "research" / "providers"))
    token = S.add_principal(app.state.auth, "client-1", "reader")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    u = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=u.run, daemon=True); t.start()
    for _ in range(100):
        if u.started:
            break
        time.sleep(0.05)
    tf = tmp_path / "tok"; tf.write_text(token); os.chmod(tf, 0o600)
    (home / "User").mkdir(parents=True, exist_ok=True)
    (home / "User" / C.CONFIG_NAME).write_text(json.dumps({"enabled": True, "server_url": f"http://127.0.0.1:{port}", "token_file": str(tf)}))
    yield {"srv": srv, "u": u, "t": t}
    u.should_exit = True; t.join(timeout=5)


def test_price_change_travels_from_the_source_to_the_cost_of_a_call_and_the_budget(chain):
    srv = chain["srv"]
    # 1) source (fixture) -> Hausmeister -> server DB (new models, then a price change)
    assert PL.run_source(srv, A, lambda u: raw(FIX)) == "applied"
    model = "z-ai/glm-5.4"
    assert srv.execute("SELECT amount FROM v_price WHERE model_id=? AND component='input'", (model,)).fetchone()[0] == "1.4"
    # 2) HTTP sync -> local copy
    st = C.sync_once()
    assert st["synced"] and st["rev"] == P.current_rev(srv) and st["last_error"] is None
    loc = C.open_local()
    assert loc.execute("SELECT amount FROM v_price WHERE model_id=? AND component='input'", (model,)).fetchone()[0] == "1.4"
    # 3) a call is costed from the LOCAL copy and recorded
    adb = ACC.connect()
    e1 = US.record(adb, loc, provider="openrouter", model=model, units=CO.tokens(inp=1_000_000, out=100_000), usage_quality="measured", task="job-1", duration_ms=2000)
    US.set_outcome(adb, e1, "success")
    c1 = adb.execute("SELECT cost_microusd,cost_quality FROM usage_event WHERE event_id=?", (e1,)).fetchone()
    assert (c1[0], c1[1]) == (int(Decimal("1.4") * 1_000_000 + Decimal("4.4") * 100_000), "derived")                   # 1.4 + 0.44 USD
    # 4) the provider raises the price; Hausmeister applies it; sync delivers it; the next call costs more, history keeps the old basis
    doc = copy.deepcopy(FIX)
    next(m for m in doc["data"] if m["id"] == model)["pricing"]["prompt"] = "0.0000021"
    assert PL.run_source(srv, A, lambda u: raw(doc)) == "applied"
    st2 = C.sync_once()
    assert st2["rev"] == P.current_rev(srv), (st2["last_error"], st2["consecutive_failures"], st2["last_try_at"])
    loc = C.open_local()
    e2 = US.record(adb, loc, provider="openrouter", model=model, units=CO.tokens(inp=1_000_000, out=100_000), usage_quality="measured", task="job-2")
    US.set_outcome(adb, e2, "failure")
    c2 = adb.execute("SELECT cost_microusd,price_basis FROM usage_event WHERE event_id=?", (e2,)).fetchone()
    assert c2[0] == int(Decimal("2.1") * 1_000_000 + Decimal("4.4") * 100_000) and c2[0] > c1[0]
    assert adb.execute("SELECT cost_microusd FROM usage_event WHERE event_id=?", (e1,)).fetchone()[0] == c1[0]          # old event keeps its price
    # 5) budget: owner-configured hard stop trips on firm spend; warn policy only warns
    BU.set_policy(adb, "global", c1[0] + c2[0] - 1, win="month", mode="warn")
    BU.set_policy(adb, "provider", c1[0], scope_id="openrouter", win="month", mode="hard")
    chk = BU.check(adb, provider="openrouter")
    assert chk["allowed"] is False and len(chk["warnings"]) == 2 and BU.check(adb, provider="claude")["allowed"] is True
    # 6) reports: failed attempt counted in the price of success
    pt = RE.per_task(adb, "openrouter")[0]
    assert pt["succeeded"] == 1 and pt["failed"] == 1 and pt["cost_per_success_microusd"] == c1[0] + c2[0]
    # 7) UI + API routes serve the same facts from the local copy
    from tollgate.server_v1 import app
    cl = TestClient(app)
    assert cl.get("/workspace").status_code == 200
    assert cl.get("/v1/provider-data/prices", params={"model": model, "component": "input"}).json()[0]["amount"] == "2.1"
    assert cl.get("/v1/accounting/budget").json()[1]["state"] == "exceeded"
    assert cl.get("/v1/accounting/report/per-task").json()[0]["cost_per_success_microusd"] == c1[0] + c2[0]


def test_everything_keeps_working_when_the_server_and_the_source_are_gone(chain):
    srv = chain["srv"]
    PL.run_source(srv, A, lambda u: raw(FIX))
    C.sync_once()
    chain["u"].should_exit = True; chain["t"].join(timeout=5)                                                            # server down
    def down(url):
        raise ConnectionError("source down")
    assert PL.run_source(srv, A, down) == "unreachable" and srv.execute("SELECT stale FROM source_health WHERE source_id='or_models_api'").fetchone()[0] == 1
    st = C.sync_once()
    assert st["consecutive_failures"] == 1 and st["synced"]
    loc = C.open_local(); adb = ACC.connect()
    e = US.record(adb, loc, provider="openrouter", model="z-ai/glm-5.4", units=CO.tokens(inp=1000), usage_quality="measured")
    assert adb.execute("SELECT cost_quality FROM usage_event WHERE event_id=?", (e,)).fetchone()[0] == "derived"          # costing works from the local copy alone
    from tollgate.server_v1 import app
    cl = TestClient(app)
    assert cl.get("/v1/provider-data/status").json()["consecutive_failures"] == 1 and cl.get("/workspace").status_code == 200
    assert len(cl.get("/v1/provider-data/models").json()) > 100


def test_unknown_stays_unknown_across_the_whole_chain(chain):
    srv = chain["srv"]
    PL.run_source(srv, A, lambda u: raw(FIX))
    P.update_price(srv, "openrouter", "z-ai/glm-5.4", "output", None)                                                      # source now reports no price
    C.sync_once()
    loc = C.open_local(); adb = ACC.connect()
    e = US.record(adb, loc, provider="openrouter", model="z-ai/glm-5.4", units=CO.tokens(inp=1_000_000, out=10), usage_quality="measured")
    r = adb.execute("SELECT cost_microusd,cost_floor_microusd,cost_quality FROM usage_event WHERE event_id=?", (e,)).fetchone()
    assert r[0] is None and r[2] == "unknown" and r[1] == 1_400_000                                                         # floor = the known input part, total unknown
    BU.set_policy(adb, "global", 1_000_000, win="month", mode="hard")
    c = BU.check(adb)
    assert c["policies"][0]["unknown_events"] == 1 and c["policies"][0]["firm_microusd"] == 0 and c["allowed"] is False     # floor alone exceeds -> stops (owner chose hard)

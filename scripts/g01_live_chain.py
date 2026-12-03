#!/usr/bin/env python3
"""G01 live end-to-end on a host that runs the provider-data server (loopback):

  live provider source (real HTTPS fetch) -> Hausmeister (production code) -> server DB -> authenticated HTTP sync
  -> fresh local copy -> costing of a call -> budget -> reports -> TollGate API

Run on the server with the deployed release:  python scripts/g01_live_chain.py --data-dir ~/.local/share/tollgate-server/data \
      --url http://127.0.0.1:8788 --token-file ~/.local/share/tollgate-server/g01-reader.token
The production DB is only READ (a temp copy takes the Hausmeister run). Exit 0 = all checks passed.
"""
import argparse
import json
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from tollgate import accounting as ACC, providerdb as P
from tollgate.accounting import budget as BU, costing as CO, reports as RE, usage as US
from tollgate.hausmeister import fetch as F, pipeline as PL
from tollgate.hausmeister.adapters import REGISTRY, openrouter_models
from tollgate.providerdb import backup as B, client as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file", required=True)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp())
    os.environ["TOLLGATE_HOME"] = str(tmp / "home")
    from tollgate.app_config import load_config
    load_config(force=True, root=tmp / "home")
    res = {}
    A = REGISTRY[("openrouter", "or_models_api")]

    # 1) real source, raw bytes + hash
    live = F.fetch_raw(A.url)
    offers = {o.model_id: o for o in openrouter_models(live.body)}
    res["live source: raw bytes, SHA-256, >100 models"] = len(live.sha256) == 64 and len(offers) > 100

    # 2) production server data (read via the authenticated API) vs the live source: the data a client would get is the provider's current data
    tok = Path(a.token_file).read_text().strip()
    cfg = {"enabled": True, "server_url": a.url, "token_file": a.token_file}
    (tmp / "home" / "User").mkdir(parents=True, exist_ok=True)
    (tmp / "home" / "User" / C.CONFIG_NAME).write_text(json.dumps(cfg))
    os.chmod(a.token_file, 0o600)

    # 3) real authenticated sync over HTTP into a brand-new local copy
    st = C.sync_once()
    res["sync over authenticated HTTP into a fresh local copy"] = st["synced"] and st["last_error"] is None and st["prices"] > 1000 and st["models"] > 400
    loc = C.open_local()
    srv = P.connect(Path(a.data_dir) / "provider.db", server=True)
    q = "SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6"
    ro = P.connect(Path(a.data_dir) / "provider.db", server=True)
    res["local copy = production server data (every price row)"] = [tuple(r) for r in loc.execute(q)] == [tuple(r) for r in ro.execute(q)] and st["rev"] == P.current_rev(ro)

    # 4) how far is the server from the provider RIGHT NOW? (information: prices move between the daily runs)
    def diffs(db):
        d = checked = 0
        for r in db.execute("SELECT model_id,component,variant,amount FROM v_price WHERE provider_id='openrouter' AND unit='1M_tokens' AND source_ids LIKE '%or_models_api%'"):
            o = offers.get(r["model_id"])
            if not o or (r["component"], r["variant"]) not in o.prices:
                continue
            checked += 1
            d += Decimal(o.prices[(r["component"], r["variant"])]) != Decimal(r["amount"])
        return d, checked
    d0, checked = diffs(loc)
    print(f"INFO server data vs live provider: {d0} of {checked} compared price rows differ right now (movement since the last daily run)")
    res[f"server data is close to the live source ({d0}/{checked} rows moved since the last run, < 5 %)"] = checked > 400 and d0 <= checked * 0.05

    # 5) Hausmeister on a COPY of production fed with the live bytes: converges to the live source, then idempotent
    B.backup(Path(a.data_dir) / "provider.db", tmp / "bk")
    cp = tmp / "copy.db"
    B.restore(sorted((tmp / "bk").glob("*.db"))[-1], cp)
    d = P.connect(cp, server=True)
    held_before = d.execute("SELECT COUNT(*) FROM held_change WHERE state='held'").fetchone()[0]
    r1 = PL.run_source(d, A, lambda u: live)
    r2 = PL.run_source(d, A, lambda u: live)
    held_new = d.execute("SELECT COUNT(*) FROM held_change WHERE state='held'").fetchone()[0] - held_before
    d1, _ = diffs(d)
    res[f"Hausmeister converges the copy to the live source (differences {d0} -> {d1}, {held_new} held for confirmation)"] = d1 == held_new and r2 == "unchanged"

    # 6) a call costed from the local copy, budget, reports
    adb = ACC.connect()
    m = next(m for m, o in offers.items() if ("input", "") in o.prices and ("output", "") in o.prices and float(o.prices[("input", "")]) > 0 and loc.execute("SELECT 1 FROM v_price WHERE model_id=? AND provider_id='openrouter'", (m,)).fetchone())
    e = US.record(adb, loc, provider="openrouter", model=m, units=CO.tokens(inp=250_000, out=40_000), usage_quality="measured", task="g01", duration_ms=1500)
    US.set_outcome(adb, e, "success")
    row = adb.execute("SELECT cost_microusd,cost_quality FROM usage_event WHERE event_id=?", (e,)).fetchone()
    expect = int((Decimal(offers[m].prices[("input", "")]) * 250_000 + Decimal(offers[m].prices[("output", "")]) * 40_000).quantize(Decimal(1)))
    res["cost of a call from the local copy = live price x usage"] = row[1] == "derived" and abs(row[0] - expect) <= 1
    BU.set_policy(adb, "global", max(1, row[0] // 2), win="month", mode="warn")
    res["budget warns (owner mode warn), call is not blocked"] = BU.check(adb)["allowed"] is True and BU.check(adb)["warnings"][0]["state"] == "exceeded"
    pt = RE.per_task(adb)[0]
    res["cost per successful task reported"] = pt["succeeded"] == 1 and pt["cost_per_success_microusd"] == row[0]
    res["no token in the local copy or accounting db"] = tok.split(":", 1)[1] not in "\n".join(loc.iterdump()) + "\n".join(adb.iterdump())

    for k, v in res.items():
        print(("PASS " if v else "FAIL ") + k)
    print(json.dumps({"passed": sum(res.values()), "total": len(res), "rev": st["rev"], "synced_prices": st["prices"], "live_models": len(offers)}))
    sys.exit(0 if all(res.values()) else 1)


if __name__ == "__main__":
    main()

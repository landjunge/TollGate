#!/usr/bin/env python3
"""S08 acceptance for a running provider-data server: integrity, interfaces, security, restore drill.

  python scripts/provider_server_acceptance.py --url http://127.0.0.1:8788 --token-file admin.token \
      --dataset docs/research/providers --backup-dir ~/.local/share/tollgate-server/backups

Writes nothing to the server's data. The restore drill restores the newest backup into a temp file.
Exit code 0 = every check passed. Output: one line per check (PASS/FAIL) + a JSON summary.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from tollgate import providerdb as P
from tollgate.providerdb import backup as B, importer as I, sync

Q = "SELECT provider_id,model_id,component,variant,quality_tier,amount,currency,unit,status FROM v_price ORDER BY 1,2,3,4,5,8"


def call(url, token=None, method="GET"):
    req = urllib.request.Request(url, method=method, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--backup-dir", required=True)
    a = ap.parse_args()
    url = a.url.rstrip("/")
    tok = Path(a.token_file).read_text().strip()
    res = {}
    j = lambda path, t=tok: json.loads(call(url + path, t)[1])  # noqa: E731
    tmp = Path(tempfile.mkdtemp())

    # --- interfaces
    res["health open, minimal"] = call(url + "/v1/health")[0] == 200 and set(json.loads(call(url + "/v1/health")[1])) == {"ok", "schema"}
    # --- security (no token / wrong token on every data route; no schema browser)
    paths = ["/v1/providers", "/v1/prices", "/v1/changes", "/v1/events", "/v1/sync/bundle", "/v1/held", "/v1/admin/status"]
    res["no token -> 401 on all data routes"] = all(call(url + p)[0] == 401 for p in paths)
    res["wrong token -> 403 on all data routes"] = all(call(url + p, "root:wrong")[0] == 403 for p in paths)
    res["no schema browser"] = all(call(url + p)[0] == 404 for p in ("/docs", "/redoc", "/openapi.json"))
    # --- integrity: API data equals the researched dataset imported into a fresh DB
    ref = P.connect(tmp / "ref.db", server=True)
    recs = I.load_files(a.dataset)
    I.import_dataset(ref, recs)
    api_prices = j("/v1/prices")
    ref_prices = [dict(r) for r in ref.execute("SELECT provider_id,model_id,component,quality_tier,variant,amount,currency,unit,status,checked_at,rev_from FROM v_price ORDER BY 1,2,3,5")]
    key = lambda r: (r["provider_id"], r["model_id"], r["component"], r["quality_tier"], r["variant"], r["unit"], r["amount"], r["status"])  # noqa: E731
    res["price rows = dataset (all)"] = len(api_prices) == len(ref_prices) > 0 and sorted(map(key, api_prices)) == sorted(map(key, ref_prices))
    res["unknown stays NULL (no estimates)"] = all((p["amount"] is None) == (p["status"] == "unknown") for p in api_prices) and not any(p["status"] == "estimated" for p in api_prices)
    # --- sync into a fresh client, offline copy readable afterwards
    client = P.connect(tmp / "client.db")
    def fetch(since, fs, es, pr):
        s, body = call(f"{url}/v1/sync/bundle?since={since}&fetch_since={fs}&event_since={es}" + (f"&max_revs={pr}" if pr else ""), tok)
        if s != 200:
            raise ConnectionError(f"HTTP {s}")
        return json.loads(body)
    res["sync from server -> client copy"] = sync.client_sync(client, fetch) == "ok" and [tuple(r) for r in client.execute(Q)] == [tuple(r) for r in ref.execute(Q)]
    res["offline: copy still readable, error recorded"] = sync.client_sync(client, lambda *x: (_ for _ in ()).throw(ConnectionError("down"))).startswith("failed") and client.execute("SELECT COUNT(*) FROM v_price").fetchone()[0] == len(ref_prices)
    # --- operation
    st = j("/v1/admin/status")
    res["status reports resources, no warnings"] = st["warnings"] == [] and st["rss_kb"] > 0 and st["disk_free_bytes"] > 0
    # --- backup / restore drill
    bk = sorted(Path(a.backup_dir).glob("provider-*.db"))
    res["backup exists, verified, single file"] = bool(bk) and B.verify(bk[-1])["rev"] >= 1 and sorted({p.suffix for p in Path(a.backup_dir).iterdir()}) == [".db", ".json"]
    if bk:
        out = tmp / "restored.db"
        f = B.restore(bk[-1], out)
        r = P.connect(out, server=True)
        res["restore drill: restored data = dataset, new epoch"] = [tuple(x) for x in r.execute(Q)] == [tuple(x) for x in ref.execute(Q)] and f["epoch"] != st["epoch"]
    # --- secrets: nothing credential-like in the public data we can read
    blob = json.dumps(api_prices) + call(url + "/v1/sync/bundle", tok)[1].decode()
    res["no token/secret in data or bundle"] = tok.split(":", 1)[1] not in blob
    for k, v in res.items():
        print(("PASS " if v else "FAIL ") + k)
    print(json.dumps({"passed": sum(res.values()), "total": len(res), "rev": st["rev"], "schema": st["schema"]}))
    sys.exit(0 if all(res.values()) else 1)


if __name__ == "__main__":
    main()

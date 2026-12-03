#!/usr/bin/env python3
"""G05 operations/recovery drill on the server host (user services): server outage with a syncing client, restart, backup,
real restore with client self-healing, migration refusal/dry-run on a copy.

  python scripts/g05_live_ops.py --data-dir D --backup-dir BK --url http://127.0.0.1:8788 --token-file T --unit tollgate-server.service
Production data is restored from its own newest backup (identical content, new epoch). Exit 0 = every check passed.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from tollgate import providerdb as P
from tollgate.providerdb import backup as B, client as C, migrations as M

Q = "SELECT provider_id,model_id,component,variant,amount,unit,status FROM v_price ORDER BY 1,2,3,4,6"


def sysctl(*a):
    return subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True)


def health(url):
    try:
        return json.loads(urllib.request.urlopen(url + "/v1/health", timeout=3).read()).get("ok") is True
    except Exception:  # noqa: BLE001
        return False


def wait(cond, secs=25):
    t = time.time()
    while time.time() - t < secs:
        if cond():
            return True
        time.sleep(0.5)
    return False


def main():
    ap = argparse.ArgumentParser()
    for k in ("data-dir", "backup-dir", "url", "token-file", "unit"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    data, tmp = Path(a.data_dir), Path(tempfile.mkdtemp())
    os.environ["TOLLGATE_HOME"] = str(tmp / "home")
    from tollgate.app_config import load_config
    load_config(force=True, root=tmp / "home")
    (tmp / "home" / "User").mkdir(parents=True, exist_ok=True)
    (tmp / "home" / "User" / C.CONFIG_NAME).write_text(json.dumps({"enabled": True, "server_url": a.url, "token_file": a.token_file}))
    res = {}
    snap = lambda: [tuple(r) for r in C.open_local().execute(Q)]  # noqa: E731
    srv_rows = lambda: [tuple(r) for r in P.connect(data / "provider.db", server=True).execute(Q)]  # noqa: E731

    res["1 client syncs from the running server"] = C.sync_once()["synced"] and snap() == srv_rows()
    before = snap()
    # server outage
    sysctl("stop", a.unit)
    res["2 server stopped: health false"] = wait(lambda: not health(a.url), 10)
    st = C.sync_once()
    res["3 outage: client records the error, copy intact and readable"] = st["consecutive_failures"] >= 1 and "unreachable" in (st["last_error"] or "") and snap() == before and st["synced"]
    st2 = C.sync_once()
    res["4 outage persists: counter grows, still no data loss"] = st2["consecutive_failures"] == st["consecutive_failures"] + 1 and snap() == before
    sysctl("start", a.unit)
    res["5 server back (restart): health true"] = wait(lambda: health(a.url), 25)
    st3 = C.sync_once()
    res["6 next sync recovers: failures reset, error cleared"] = st3["consecutive_failures"] == 0 and st3["last_error"] is None and snap() == srv_rows()
    # backup + real restore with client self-healing
    bk = B.backup(data / "provider.db", a.backup_dir)
    res["7 backup verified (hash + integrity), single file"] = bool(B.verify(bk)["rev"] >= 1) and not list(Path(a.backup_dir).glob("*.db-wal"))
    epoch_before = C.status()["epoch"]
    sysctl("stop", a.unit)
    B.restore(bk, data / "provider.db")
    sysctl("start", a.unit)
    res["8 restore: server restarts on the restored data"] = wait(lambda: health(a.url), 25)
    st4 = C.sync_once()
    res["9 client detects the restore (new epoch) and heals automatically"] = st4["epoch"] != epoch_before and st4["last_error"] is None and snap() == srv_rows()
    # migration safety on a COPY
    cp = tmp / "m.db"
    shutil.copy(data / "provider.db.before-restore", cp)
    d = P.connect(cp, server=True)
    reg = {1: lambda db: db.execute("ALTER TABLE provider ADD COLUMN note TEXT")}
    res["10 migration dry-run on a copy: step applies, foreign keys intact"] = M.migrate(d, 2, reg) == 2 and d.execute("PRAGMA foreign_key_check").fetchall() == []
    d.execute("UPDATE schema_info SET v='99' WHERE k='schema_version'")
    d.close()
    try:
        P.connect(cp, server=True)
        refused = False
    except P.SchemaTooNew:
        refused = True
    res["11 database from a newer TollGate is refused, untouched"] = refused
    res["12 service is enabled for start after reboot + timers present"] = sysctl("is-enabled", a.unit).stdout.strip() == "enabled" and "tollgate-backup.timer" in sysctl("list-timers", "--all", "--no-pager").stdout and "tollgate-hausmeister.timer" in sysctl("list-timers", "--all", "--no-pager").stdout
    for k, v in res.items():
        print(("PASS " if v else "FAIL ") + k)
    print(json.dumps({"passed": sum(res.values()), "total": len(res)}))
    sys.exit(0 if all(res.values()) else 1)


if __name__ == "__main__":
    main()

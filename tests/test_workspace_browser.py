"""T07 browser probe (headless Chrome via DevTools protocol; no window). Opt-in: TOLLGATE_BROWSER_TESTS=1 (needs Chrome + node)."""
import datetime
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHROME = os.environ.get("CHROME_BIN") or next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "", shutil.which("chromium") or "") if p and Path(p).exists()), None)
pytestmark = pytest.mark.skipif(not (os.environ.get("TOLLGATE_BROWSER_TESTS") == "1" and CHROME and shutil.which("node")), reason="opt-in browser probe (TOLLGATE_BROWSER_TESTS=1, Chrome, node)")


def test_workspace_in_a_real_browser(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    seed = f'''
import sys, datetime
sys.path.insert(0, "{ROOT / "src"}")
from pathlib import Path
from tollgate import accounting as ACC
from tollgate.accounting import accounts as AC, usage as US, costing as CO, budget as BU
from tollgate.providerdb import client, importer as I
from tollgate.app_config import load_config; load_config(force=True, root=Path("{home}"))
loc = client.open_local(); I.import_dataset(loc, I.load_files("{ROOT / "docs" / "research" / "providers"}"))
loc.execute("UPDATE sync_state SET last_ok_at=?,epoch='e',rev=1", (datetime.datetime.now(datetime.timezone.utc).isoformat(),))
adb = ACC.connect(); AC.add_account(adb, "openrouter-main", "openrouter", "api", credential_ref="env:OPENROUTER_API_KEY", pdb=loc)
US.add_balance(adb, "openrouter-main", amount_microusd=12_500_000, quality="measured", as_of="2026-12-01T00:00:00+00:00")
m = loc.execute("SELECT model_id FROM v_price WHERE provider_id='openrouter' AND component='input' AND status='official' LIMIT 1").fetchone()[0]
for i in range(5):
    US.record(adb, loc, provider="openrouter", model=m, units=CO.tokens(inp=500000), usage_quality="measured", account="openrouter-main", task=f"t{{i}}")
BU.set_policy(adb, "global", 4_000_000, win="month")
'''
    env = {**os.environ, "TOLLGATE_HOME": str(home), "PYTHONPATH": str(ROOT / "src")}
    subprocess.run([sys.executable, "-c", seed], check=True, env=env)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "tollgate.server_v1:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"], env={**env, "HOST": "127.0.0.1"})
    try:
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.25)
        out = tmp_path / "shots"; out.mkdir()
        r = subprocess.run(["node", str(ROOT / "scripts" / "workspace_browser_probe.mjs"), f"http://127.0.0.1:{port}/workspace", str(out)], capture_output=True, text=True, timeout=120, env={**os.environ, "CHROME_BIN": CHROME})
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.count("PASS ") == 9 and "FAIL" not in r.stdout
    finally:
        srv.terminate()
        srv.wait(timeout=10)

"""Reporting must distinguish unknown usage from a measured zero day."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from tollgate import usage_ledger
from tollgate.control_plane import control_snapshot


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "permission",
        "broken",
        "utf8",
        "array",
        "totals",
        "amount",
        "negative",
        "nan",
        "date",
        "future",
        "yesterday",
        "provider",
        "consumer",
        "corrupt",
        "zero",
        "paid",
    ],
)
def test_dashboard_usage_is_read_only(tmp_path, monkeypatch, case):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    path = usage_ledger.usage_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = usage_ledger._empty_day()
    if case == "totals":
        del data["totals"]
    elif case == "amount":
        data["totals"]["usd"] = "abc"
    elif case == "negative":
        data["totals"]["usd"] = -1
    elif case == "nan":
        data["totals"]["usd"] = float("nan")
    elif case == "date":
        del data["day"]
    elif case in ("future", "yesterday"):
        data["day"] = (
            date.today() + timedelta(days=1 if case == "future" else -1)
        ).isoformat()
    elif case in ("provider", "consumer"):
        data[case + "s"]["test"] = {"usd": None}
    elif case == "corrupt":
        data["_corrupt"] = True
    elif case == "paid":
        data["totals"].update(usd=3.12, calls=8, errors=2)
    raw = {"broken": b"{", "array": b"[]", "utf8": b"\xff"}.get(
        case, json.dumps(data).encode()
    )
    if case != "missing":
        path.write_bytes(raw)
    with monkeypatch.context() as patch:
        if case == "permission":
            read = Path.read_bytes

            def denied(p):
                if p == path:
                    raise PermissionError
                return read(p)

            patch.setattr(Path, "read_bytes", denied)
        usage = usage_ledger.usage_summary(root=tmp_path)
        control = control_snapshot(root=tmp_path)
    assert (path.read_bytes() if path.exists() else None) == (
        None if case == "missing" else raw
    )
    assert control["usage_status"] == usage["usage_status"]
    if case in ("zero", "paid"):
        assert usage["ok"] and control["usage_status"] == "available"
        for k in ("usd", "calls", "errors"):
            assert control["summary"][k] == data["totals"][k]
        return
    assert (
        not usage["ok"]
        and "unavailable" in control["headline"]
        and "$0" not in control["headline"]
    )
    assert control["protection_summary"]["usd_spent_today"] is None
    assert all(control["summary"][k] is None for k in ("usd", "calls", "errors"))
    assert any(item["code"].startswith("usage_") for item in control["attention"])
    for row in control["providers"] + control["consumers"]:
        assert (
            row["usd"] is None
            and row["calls"] is None
            and row["status"] == (
                "disabled" if row.get("enabled") is False
                else "circuit_open" if row.get("circuit") == "open"
                else "usage_unavailable"
            )
        )
    assert all(row["remaining_usd"] is None for row in control["consumers"])


def test_control_http_and_rendered_values(tmp_path, monkeypatch):
    import shutil
    import subprocess
    from fastapi.testclient import TestClient
    from tollgate import consumers
    from tollgate.server_v1 import app

    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    monkeypatch.delenv("TOLLGATE_REQUIRE_AUTH", raising=False)
    consumers.clear_cache()
    path = usage_ledger.usage_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    client = TestClient(app)
    fixtures = []
    for raw in (None, b"{", json.dumps(usage_ledger._empty_day()).encode()):
        if raw is not None:
            path.write_bytes(raw)
        usage = client.get("/v1/usage").json()
        control = client.get("/v1/control").json()
        assert usage["usage_status"] == control["usage_status"]
        assert (path.read_bytes() if path.exists() else None) == raw
        fixtures.append(control)
    assert [r["summary"]["usd"] for r in fixtures] == [None, None, 0]
    client.close()
    if not shutil.which("node"):
        pytest.skip("Node required for embedded JS rendering")
    html = (Path(__file__).parents[1] / "src/tollgate/dashboard_html.py").read_text()
    js = html[html.index("function esc(") : html.index("async function api(")]
    js += html[html.index("function setStatus(") : html.index("function renderProve(")]
    harness = """
const assert = require('node:assert/strict');
const document = {querySelectorAll: () => []};
const dom = {};
const $ = id => dom[id] ??= {style: {setProperty() {}}, classList: {add() {}}};
for (const state of JSON.parse(require('fs').readFileSync(0,'utf8'))) {
  const valid = state.usage_status === 'available';
  state.consumers = [{consumer:'example', protected:true, max_usd_day:5,
    status:valid?'ok':'usage_unavailable', calls:state.summary.calls, usd:state.summary.usd}];
  state.resilience = {score: 65, reliability_fallback: valid ? null : {score: 50}};
  setStatus(state);
  renderOverview(state, null);
  assert.equal(dom.ringVal.textContent, valid ? '65' : '≈65');
  renderAgents(state);
  renderProviders(state);
  assert.equal(dom.stats.innerHTML.includes('$0.00'),valid);
  assert.equal(dom.agentsList.innerHTML.includes('$0.0000'),valid);
  assert.equal(dom.agentsList.innerHTML.includes('class="bar '),valid);
  if (!valid) {
    assert.ok(dom.stats.innerHTML.includes('—'));
    assert.notEqual(dom.statusText.textContent, 'PROTECTED');
  }
}
"""
    subprocess.run(
        ["node", "-e", js + harness], input=json.dumps(fixtures), text=True, check=True
    )


def test_missing_usage_keeps_independent_provider_alerts(tmp_path, monkeypatch):
    from tollgate import control_plane, resilience

    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    providers = {"example": {}, "inactive": {}, "normal": {}}
    monkeypatch.setattr(control_plane, "load_config", lambda: {"providers": providers})
    monkeypatch.setattr(control_plane, "is_provider_enabled", lambda pid: pid != "inactive")
    monkeypatch.setattr(control_plane, "_circuit_map", lambda: {"example": {"state": "open"}})
    state = control_snapshot(root=tmp_path)
    rows = {r["provider"]: r for r in state["providers"]}
    assert state["usage_status"] == "missing"
    assert rows["example"]["status"] == "circuit_open"
    assert rows["inactive"]["status"] == "disabled"
    assert rows["normal"]["status"] == "usage_unavailable"
    assert all(r["calls"] is None and r["usd"] is None for r in rows.values())
    assert {"provider_health", "usage_missing"} <= {a["code"] for a in state["attention"]}
    warnings = resilience.resilience_score(root=tmp_path)["warnings"]
    assert "Circuit OPEN on example" in warnings
    assert not usage_ledger.usage_path(tmp_path).exists()


def test_neutral_resilience_only_for_unknown_scores(tmp_path, monkeypatch):
    from tollgate import resilience
    from tollgate.certificate import build_certificate

    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    row = {"provider": "example", "enabled": True, "circuit": "closed", "score": None}
    monkeypatch.setattr(resilience, "provider_health", lambda **kw: [row])
    fallback = {"score": 50.0, "providers": ["example"]}
    result = resilience.resilience_score(root=tmp_path)
    assert result["dimensions"]["reliability"] == 50
    assert result["reliability_fallback"] == fallback
    assert any("neutral" in warning for warning in result["warnings"])
    assert build_certificate(root=tmp_path)["reliability_fallback"] == fallback
    row["score"] = 0
    result = resilience.resilience_score(root=tmp_path)
    assert result["dimensions"]["reliability"] == 0
    assert result["reliability_fallback"] is None

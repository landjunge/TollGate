import base64
import re
from pathlib import Path

from fastapi.testclient import TestClient

from tollgate import consumers, dashboard_html
from tollgate.server_v1 import app

client = TestClient(app)


def test_dashboard_has_shared_header_and_brand():
    html = client.get("/dashboard").text
    assert "data-product-header" in html
    assert "/static/np/networkpunkt-appbar.css" in html
    assert "--brand: #e77745" in html


def test_static_header_assets_whitelist():
    assert client.get("/static/np/networkpunkt-appbar.js").status_code == 200
    assert client.get("/static/np/np-appbar-tollgate-dark-256.png").headers["content-type"] == "image/png"
    assert client.get("/static/np/np-appbar-4allpass-dark-256.png").status_code == 200
    assert client.get("/static/np/..%2Fserver_v1.py").status_code == 404
    assert client.get("/static/np/secret.txt").status_code == 404


def test_dashboard_header_is_three_zone_100px_with_original_wordmark():
    html = client.get("/dashboard").text
    assert "grid-template-columns: minmax(190px, 1fr) auto minmax(190px, 1fr)" in html
    assert "height: 100px" in html
    assert '<div class="np-appbar-host" data-product-header></div>' in html
    assert '<details class="header-more" id="headerMore">' in html
    assert 'aria-label="More tools"' in html
    assert 'alt="TOLLGATE"' in html
    german = dashboard_html.dashboard_html("de")
    assert 'aria-label="Weitere Werkzeuge"' in german
    assert 'alt="TOLLGATE"' in german
    match = re.search(
        r'class="brand-mark".*?src="data:image/svg\+xml;base64,([^"]+)"', html
    )
    assert match, "original wordmark data URI missing"
    svg = base64.b64decode(match.group(1)).decode("utf-8")
    assert '<tspan fill="#ffffff">Toll</tspan>' in svg
    assert '<tspan fill="#e77745">Gate</tspan>' in svg
    assert "currentColor" not in svg
    # The data URI is the unchanged original asset, byte for byte.
    original = Path(__file__).resolve().parents[1] / "assets/design/wordmarks/TollGate-dark.svg"
    assert base64.b64decode(match.group(1)) == original.read_bytes()


def test_dashboard_cards_use_neutral_contours_not_brand_frames():
    html = client.get("/dashboard").text
    assert ".card, .auth-bar, .lang-switch { border-color: var(--line); }" in html
    assert ".card, .auth-bar, .badge, .lang-switch { border-color: var(--brand); }" not in html
    assert ".card, .auth-bar, .badge, .lang-switch" not in html


def test_secondary_header_tools_live_behind_the_plus_disclosure():
    html = client.get("/dashboard").text
    header = html.split("<header>", 1)[1].split("</header>", 1)[0]
    assert 'id="headerMore"' in header
    assert 'id="btnSetup"' in header and 'id="apiKey"' in header
    assert header.index('id="headerMore"') < header.index('id="btnSetup"')
    assert "data-product-header" in header
    # The appbar host is the centre zone, not nested inside the tools area.
    assert '<div class="np-appbar-host" data-product-header></div>' in header


def test_embedded_dashboard_keeps_workspace_and_blocks_frames():
    response = client.get("/dashboard?embed=1")
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["x-frame-options"] == "DENY"
    html = response.text
    assert '<div class="embedded-toolbar">' in html
    assert not any(marker in html for marker in (
        "<header>", 'class="brand-mark"', "data-product-header",
        "__tgFamilySwitch", "networkpunkt-product-header.js", "networkpunkt-appbar.css",
    ))
    for name in ("overview", "agents", "providers", "prove", "audit"):
        assert html.count(f'data-view="{name}"') == 1
        assert html.count(f'id="view-{name}"') == 1
    for control in ("statusBadge", "headerMore", "btnSetup", "apiKey"):
        assert html.count(f'id="{control}"') == 1


def test_embed_is_an_exact_opt_in_and_survives_dashboard_settings():
    with TestClient(app) as browser:
        embedded = browser.get("/dashboard?embed=1&lang=de&mode=expert")
        assert '<html lang="de">' in embedded.text
        assert 'href="?lang=en&amp;mode=expert&amp;embed=1"' in embedded.text
        assert 'href="?mode=plain&amp;lang=de&amp;embed=1"' in embedded.text
        assert len(embedded.headers.get_list("set-cookie")) == 2

        for query in ("", "?embed=0", "?embed=true", "?embed=1&embed=1", "?embed=0&embed=1"):
            response = browser.get("/dashboard" + query)
            assert '<html lang="de">' in response.text
            assert 'href="?lang=en&amp;mode=expert"' in response.text
            assert "data-product-header" in response.text
            assert '<div class="embedded-toolbar">' not in response.text


def test_dashboard_layouts_share_consumer_authorization(monkeypatch, tmp_path):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    monkeypatch.setenv("TOLLGATE_REQUIRE_AUTH", "1")
    account = consumers.add_consumer("dashboard-probe", admin=False)
    assert account["ok"]
    key = f"dashboard-probe:{account['secret']}"
    with TestClient(app) as browser:
        for path in ("/dashboard", "/dashboard?embed=1"):
            page = browser.get(path)
            assert page.status_code == 200
            headers = {"Referer": str(page.url)}
            assert browser.get("/v1/control", headers=headers).status_code == 401
            headers["X-Consumer-Key"] = key
            control = browser.get("/v1/control", headers=headers)
            assert control.status_code == 200
            assert control.json()["consumer"] == "dashboard-probe"
            assert browser.post("/v1/config", headers=headers, json={}).status_code == 401
    consumers.clear_cache()


def test_family_name_row_kiros_icon_and_assets_on_both_pages():
    client = TestClient(app)
    for path in ("/dashboard", "/workspace"):
        html = client.get(path).text
        assert "data-family-row" in html
        assert "/static/np/tollgate-family-row.js" in html
    row = client.get("/static/np/tollgate-family-row.js")
    assert row.status_code == 200 and "KirOS" in row.text and "KiraBridge" in row.text
    icon = client.get("/static/np/kiros-product-icon.svg")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/svg+xml"
    assert client.get("/static/np/tollgate-family-row.js/../x").status_code == 404


def test_family_agent_accent_uses_original_utf8_identity_and_explicit_color():
    import json
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = dashboard_html.dashboard_html("de", embedded=True)
    js = html[html.index("function agentAccent("):html.index("function cardTone(")]
    agents = [{"consumer": name} for name in ("Kira", "kira", "Agent Ä", "A😀")]
    agents.append({"consumer": "Kira", "color": "#123456"})
    agents.append({"consumer": "Kira", "color": "red;display:none"})
    palette = "79cbd5 e8a77c b3a5f4 e99abe 9fc6ff 86cea0 e3c571 94b2ed".split()
    colors = []
    for agent in agents:
        value = 2166136261
        for byte in ("agent:" + agent["consumer"]).encode():
            value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
        colors.append("#" + palette[value % 8])
    colors[-2] = "#123456"
    source = js + "console.log(JSON.stringify(" + json.dumps(agents) + ".map(agentAccent)))"
    assert json.loads(subprocess.check_output([node, "-e", source], timeout=30)) == colors

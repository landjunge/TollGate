"""Family-design shared module + native host checks (no provider/OS action)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate.server_v1 import app

ROOT = Path(__file__).resolve().parents[1]
NP = ROOT / "src" / "tollgate" / "static" / "np"
MACOS = ROOT / "native" / "macos"

client = TestClient(app)


def test_shared_module_files_match_sha256():
    sums = {}
    for line in (
        (NP / "networkpunkt-appbar-SHA256SUMS").read_text(encoding="utf-8").splitlines()
    ):
        if not line.strip():
            continue
        digest, _, name = line.partition("  ")
        sums[name.strip()] = digest.strip()
    assert len(sums) == 13
    bundle = json.loads(
        (NP / "networkpunkt-appbar-bundle.json").read_text(encoding="utf-8")
    )
    assert bundle["version"] == "1.2.2"
    assert set(bundle["files"]) <= set(sums)
    for name, expected in sums.items():
        assert hashlib.sha256((NP / name).read_bytes()).hexdigest() == expected, name
    # The SHA list itself is pinned.
    assert hashlib.sha256(
        (NP / "networkpunkt-appbar-SHA256SUMS").read_bytes()
    ).hexdigest() == (
        "9f1c4291838b4a6877879bee7f6cdc3000459e5da66fe7b9e0a914d39219f92a"
    )


def test_dashboard_has_family_switch_bridge_and_open_target():
    html = client.get("/dashboard").text
    assert "data-product-header" in html
    assert "mountProductHeader" in html
    assert "openTarget: (appId) => window.__tgFamilySwitch(appId)" in html
    assert "messageHandlers.familySwitch" in html
    # Only the catalog id crosses the boundary; no URL/PID/argv in the bridge.
    assert "postMessage({requestId: requestId, appId: appId})" in html


def test_static_header_assets_whitelist_still_serve():
    assert client.get("/static/np/networkpunkt-appbar.js").status_code == 200
    assert client.get("/static/np/networkpunkt-appbar.css").status_code == 200
    assert client.get("/static/np/networkpunkt.css").status_code == 200
    assert client.get("/static/np/np-appbar-tollgate-dark-256.png").status_code == 200
    assert client.get("/static/np/..%2Fserver_v1.py").status_code == 404


@pytest.mark.skipif(sys.platform != "darwin", reason="SwiftUI require macOS")
def test_native_host_typechecks():
    assert shutil.which("swiftc"), "macOS acceptance requires swiftc"
    result = subprocess.run(
        [
            "swiftc",
            "-target",
            "x86_64-apple-macos13.0",
            "-typecheck",
            "FamilySwitch.swift",
            "FamilyShell.swift",
            "FamilyWindowMagnet.swift",
            "NativeBackend.swift",
            "Showbox.swift",
            "Workspace.swift",
            "Desk.swift",
            "main.swift",
        ],
        cwd=str(MACOS),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_magnet_toggle_exists_only_with_the_native_handler_and_cannot_set_state():
    from tollgate import dashboard_html

    bridge = dashboard_html._FAMILY_BRIDGE
    assert "messageHandlers.magnet" in bridge and "if (!handler) return;" in bridge
    assert 'postMessage({action: "toggle"})' in bridge  # the page may only ask for a toggle
    main = (MACOS / "main.swift").read_text(encoding="utf-8")
    assert "WKWebView" not in main and "NSHostingView" in main
    assert "func toggleMagnet() { magnet?.toggle() }" in main
    assert "FamilyWindowMagnet(window: window" in main


def test_magnet_texts_are_translated_on_both_pages():
    from tollgate import dashboard_html, workspace_html

    for lang, marker in (("de", "Magnet an:"), ("en", "Magnet on:")):
        for page in (dashboard_html.dashboard_html(lang), workspace_html.workspace_html(lang)):
            assert marker in page and "{{ui.magnet" not in page


def test_magnet_toggle_sits_inside_the_header_group_not_over_its_controls():
    from tollgate import dashboard_html

    bridge = dashboard_html._FAMILY_BRIDGE
    assert 'document.querySelector(".header-right")' in bridge and "right.insertBefore(button" in bridge
    assert ".tg-magnet-toggle.inline { position: static; }" in dashboard_html.dashboard_html("de")


def test_native_family_header_keeps_version_out_of_the_magnet_item():
    host = (MACOS / "main.swift").read_text(encoding="utf-8")
    shell = (MACOS / "FamilyShell.swift").read_text(encoding="utf-8")
    magnet = host.split('case "toolbar.magnet":', 1)[1].split("return item", 1)[0]
    assert 'toolbar.centeredItemIdentifier = .init("toolbar.magnet")' in host
    assert "item.view = button" in magnet and "NSTextField" not in magnet
    assert '.init("toolbar.sidebar"), .init("toolbar.inspector")' in host
    assert 'window.title = "TollGate"' in host
    assert 'object(forInfoDictionaryKey: "CFBundleShortVersionString")' in shell
    identity = shell.split("private var identity:", 1)[1]
    assert identity.index("VStack") < identity.index('Text("Toll")') < identity.index("Text(version") < identity.index("HeaderLight")

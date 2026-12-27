"""T07: cost/usage/budget workspace - structure, i18n, safety, pure UI logic (node), routes."""
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tollgate import workspace_html as W

ROOT = Path(__file__).resolve().parent.parent


class Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.ids, self.roles, self.text = [], {}, [], ""
        self.stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if "id" in a:
            self.ids[a["id"]] = (tag, a)
        if "role" in a:
            self.roles.append((a["role"], a))
        self.stack.append(tag)

    def handle_data(self, d):
        if "script" not in self.stack and "style" not in self.stack:
            self.text += d

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()


def parse(html):
    c = Collect()
    c.feed(html)
    return c


def test_window_structure_matches_the_kirabridge_layout():
    c = parse(W.workspace_html("de"))
    assert any("data-product-header" in a for t, a in c.tags if t == "div")                               # shared header with the tool icons
    assert "header" in {t for t, _ in c.tags}
    for i in ("toggleLeft", "toggleRight", "settings", "resetLayout", "left", "center", "right", "filter", "tree", "detail", "panel", "syncNow", "stSync", "stCounts", "stWarn"):
        assert i in c.ids, i
    assert c.ids["left"][0] == "aside" and c.ids["right"][0] == "aside" and c.ids["center"][0] == "main"
    assert not [a for r, a in c.roles if r == "separator"]                                              # fixed widths: nothing to drag
    tabs = [a for r, a in c.roles if r == "tab" and "data-tab" in a]
    assert [a["data-tab"] for a in tabs] == ["cost", "usage", "budget", "compare"] and all(a.get("aria-controls") == "panel" for a in tabs)
    assert [r for r, _ in c.roles].count("tablist") == 3 and "tabpanel" in [r for r, _ in c.roles] and "status" in [r for r, _ in c.roles] and "toolbar" in [r for r, _ in c.roles]
    for k in ("K1", "K2", "K3", "K4"):
        assert k in c.text                                                                                  # selectable-tab markers
    assert c.ids["toggleLeft"][1]["aria-pressed"] == "true" and c.ids["toggleLeft"][1].get("aria-label")


def test_no_unresolved_markers_and_no_innerhtml_from_data():
    for lang in ("de", "en"):
        html = W.workspace_html(lang)
        assert not re.findall(r"__[A-Z][A-Z_]+__", html)
        assert "innerHTML" not in html and "outerHTML =" not in html and "document.write" not in html and "eval(" not in html


def test_language_catalogs_are_complete_and_pages_are_localised():
    assert set(W.LABELS["de"]) == set(W.LABELS["en"])
    assert "Kosten &amp; Anbieter" in parse(W.workspace_html("de")).text or "Kosten & Anbieter" in parse(W.workspace_html("de")).text
    assert "Costs & providers" in parse(W.workspace_html("en")).text
    assert '<html lang="en">' in W.workspace_html("en")


def test_embedded_variant_drops_the_family_header_but_keeps_the_panes():
    full, emb = W.workspace_html("de"), W.workspace_html("de", embedded=True)
    assert "data-product-header" in full and "data-product-header" not in emb and "mountProductHeader" not in emb
    c = parse(emb)
    assert {"left", "center", "right", "tabs", "stSync"} <= set(c.ids) and "embed=1" in emb


NODE = shutil.which("node")


def _logic(js_expr: str):
    lang = W.LABELS["de"]
    script = f"const T = {json.dumps(lang)}; const TABS = {json.dumps(list(W.TABS))};\n{W.LOGIC_PURE}\nconsole.log(JSON.stringify({js_expr}));"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_layout_state_is_normalised_ignores_stored_widths_and_survives_garbage():
    d = _logic("normLayout(null)")
    assert "leftW" not in d and "rightW" not in d and d["tab"] == "cost" and d["leftVisible"] and d["rightVisible"] and d["selected"] is None
    r = _logic('normLayout({leftW: 99999, rightW: -5, tab: "evil", leftVisible: false, selected: {type: "provider", id: "x"}, group: "month"})')
    assert "leftW" not in r and "rightW" not in r and r["tab"] == "cost" and r["leftVisible"] is False and r["selected"] == {"type": "provider", "id": "x"} and r["group"] == "month"
    bad = _logic('normLayout({leftW: "abc", selected: {type: "<script>", id: "x"}, group: "year", rightVisible: "yes"})')
    assert "leftW" not in bad and bad["selected"] is None and bad["group"] == "day" and bad["rightVisible"] is True
    assert _logic('loadLayout({getItem: () => "{not json"})')["tab"] == "cost"
    assert _logic('loadLayout({getItem: () => { throw new Error("denied") }})')["tab"] == "cost"        # storage blocked: defaults, no crash
    assert _logic('saveLayout({setItem: () => { throw new Error("quota") }}, normLayout(null))') is False


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_tabs_wrap_and_money_never_guesses():
    assert _logic('[nextTab("cost", -1), nextTab("compare", 1), nextTab("usage", 1)]') == ["compare", "cost", "budget"]
    assert _logic("[fmtUsd(null), fmtUsd(undefined), fmtUsd(0), fmtUsd(1500000), fmtUsd(-5500000), fmtUsd(12345)]") == ["unbekannt", "unbekannt", "$0.00", "$1.50", "-$5.50", "$0.012345"]
    assert _logic("[ageText(null), ageText(30), ageText(600), ageText(7200), ageText(400000)]") == ["noch nie abgeglichen", "30 s", "10 min", "2 h", "5 d"]
    assert _logic('[qualityLabel("derived"), qualityLabel("unknown"), qualityLabel("weird")]') == ["berechnet", "unbekannt", "weird"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    from tollgate.app_config import load_config
    load_config(force=True, root=tmp_path)
    from tollgate.server_v1 import app
    return TestClient(app)


def test_route_serves_the_page_in_both_languages_and_embedded_mode(client):
    r = client.get("/workspace", params={"lang": "en"})
    assert r.status_code == 200 and "Costs &amp; providers" in r.text or "Costs & providers" in r.text
    assert "tollgate_lang=en" in r.headers.get("set-cookie", "")
    assert "Kosten" in client.get("/workspace", params={"lang": "de"}).text
    e = client.get("/workspace", params={"embed": "1"})
    assert e.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in e.headers["content-security-policy"] and "data-product-header" not in e.text
    assert "x-frame-options" not in client.get("/workspace").headers


def test_side_columns_have_one_fixed_width_and_cannot_be_dragged():
    for lang in ("de", "en"):
        html = W.workspace_html(lang)
        assert "--side:292px" in html and "var(--side) minmax(0,1fr) var(--side)" in html
        assert "resizer" not in html and "col-resize" not in html and "setPointerCapture" not in html


def test_showbox_tabs_per_side_with_the_pinned_module_and_an_off_switch(monkeypatch):
    """Family design #811: optional Showbox tab on each side; the pinned module is a byte copy."""
    import hashlib
    from importlib.resources import files

    html = W.workspace_html("de")
    for side in ("left", "right"):
        for ident in ("sbTabs", "sbMain", "sbShow", "sbPaneMain", "sbPaneShow", "sbHost", "sbToggle"):
            assert f'id="{ident}{side}"' in html
    assert 'data-showbox-base="https://' in html and "/static/np/tollgate-showbox.js" in html
    assert "#tabs [role=tab]" in html  # the centre tab logic must not capture the side tabs
    monkeypatch.setenv("TOLLGATE_SHOWBOX_BASE_URL", "")
    assert 'data-showbox-base=""' in W.workspace_html("de")  # an empty URL switches the tabs off
    assert 'data-showbox-base=""' in W.workspace_html("de", embedded=True)
    # A new selection brings the details in front of an open right Showbox.
    adapter = files("tollgate").joinpath("static/np/tollgate-showbox.js").read_text()
    assert 'dispatchEvent(new Event("tollgate:select"))' in html and '"tollgate:select"' in adapter
    assert "programOpen() &&" in adapter  # no campaign requests outside the Program tab
    help_groups = json.loads(files("tollgate").joinpath("static/np/hilfe-tollgate.json").read_text())["gruppen"]
    explained = {name for e in help_groups[0]["eintraege"] for name in [e["name"], *e.get("knoepfe", [])]}
    texts = W.LABELS["de"]
    for key in ("tab_cost", "tab_usage", "tab_budget", "tab_compare", "sync_now", "reset_layout", "settings", "providers"):
        assert texts[key] in explained, key
    pinned = files("tollgate").joinpath("static/np/showbox.mjs").read_bytes()
    assert hashlib.sha256(pinned).hexdigest() == "d1d9da518396cc2b987870d53d4c2e752072f193a2c3283c32b2f8061b087053"


def test_showbox_assets_are_served_from_the_fixed_whitelist():
    from fastapi.testclient import TestClient

    from tollgate.server_v1 import app

    client = TestClient(app)
    for name, kind in (("family-story.mjs", "javascript"), ("showbox.mjs", "javascript"), ("showbox.css", "css"), ("tollgate-showbox.js", "javascript")):
        r = client.get(f"/static/np/{name}")
        assert r.status_code == 200 and kind in r.headers["content-type"], name
    assert client.get("/static/np/showbox.mjs.bak").status_code == 404


@pytest.mark.skipif(not NODE, reason="node not installed")
def test_family_panel_fit_preserves_center_and_requested_state():
    assert _logic("fitPanels(1256, LAYOUT_DEFAULT)") == {"left": True, "right": True}
    for width in (1255, 963):
        assert _logic(f"fitPanels({width}, LAYOUT_DEFAULT)") == {"left": True, "right": False}
    assert _logic("fitPanels(962, LAYOUT_DEFAULT)") == {"left": False, "right": False}
    assert _logic("fitPanels(963, {...LAYOUT_DEFAULT, leftVisible:false})") == {"left": False, "right": True}

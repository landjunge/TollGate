"""T07: cost / usage / budget workspace - the KiraBridge window structure for TollGate (standalone and embedded).

Structure (same shape as the KiraBridge desktop window): shared product header with the tool icons, a title bar with
independent sidebar switches and settings, left sidebar (providers, accounts, plans, models), centre with tabs
(cost, usage, budget, comparison), right sidebar (context: tariff details, remaining credit, limits, reset times)
and a status bar. Sidebars collapse independently, resize by drag or keyboard, and the layout persists.

All dynamic text is inserted with textContent (no innerHTML from data).
"""
from __future__ import annotations

import json
import re
from importlib.resources import files

from tollgate import i18n
from tollgate.dashboard_html import _FAMILY_BRIDGE, _FAMILY_CSS, _FAMILY_HEADER, _FAMILY_MODULE

LABELS = {
    "de": {
        "title": "Kosten & Anbieter", "left": "Anbieter, Konten, Abos und Modelle", "right": "Details", "center": "Übersichten",
        "toggle_left": "Linke Seitenleiste ein-/ausblenden", "toggle_right": "Rechte Seitenleiste ein-/ausblenden", "settings": "Einstellungen",
        "reset_layout": "Ansicht zurücksetzen", "search": "Suchen …", "providers": "Anbieter", "accounts": "Konten", "account": "Konto", "models": "Modelle", "plans": "Abos",
        "sb_left_main": "Anbieter", "sb_right_main": "Details", "sb_tab": "Showbox", "sb_setting_left": "Showbox-Tab links", "sb_setting_right": "Showbox-Tab rechts", "tab_cost": "Kosten", "tab_usage": "Verbrauch", "tab_budget": "Budget", "tab_compare": "Vergleich",
        "select_hint": "Wähle links einen Anbieter, ein Konto oder ein Modell.", "loading": "Lädt …", "empty": "Keine Daten", "unknown": "unbekannt",
        "q_measured": "gemessen", "q_derived": "berechnet", "q_estimated": "geschätzt", "q_unknown": "unbekannt", "q_observed": "beobachtet",
        "firm": "Fest", "estimated": "Geschätzt", "unknown_events": "Unbekannt", "events": "Ereignisse", "period": "Zeitraum", "provider": "Anbieter",
        "sync_now": "Jetzt abgleichen", "synced": "Stand", "never": "noch nie abgeglichen", "offline": "Server nicht erreichbar – lokale Kopie in Gebrauch",
        "age_warn": "Daten älter als 7 Tage (Hinweis, keine Sperre)", "day": "Tag", "month": "Monat", "limit": "Grenze", "used": "Verbraucht", "remaining": "Rest",
        "window": "Fenster", "reset": "Reset", "state": "Zustand", "mode": "Modus", "credit": "Restguthaben", "certain": "sicher", "uncertain": "unsicher",
        "tasks": "Aufgaben", "succeeded": "erfolgreich", "success_rate": "Erfolgsquote", "cost_per_success": "Kosten je Erfolg", "list_price": "Listenpreis /1M Eingabe",
        "no_credit": "Kein Guthabenstand erfasst", "prices": "Preise", "status": "Status", "error_prefix": "Fehler", "auth_hint": "Zugangsschlüssel im Dashboard setzen (Feld „Schlüssel“).",
        "at_least": "mindestens", "key_hint": "Taste", "scope": "Bereich", "s_ok": "in Ordnung", "s_warn": "Warnung", "s_exceeded": "Grenze erreicht", "m_warn": "nur Warnung", "m_hard": "Sperre",
    },
    "en": {
        "title": "Costs & providers", "left": "Providers, accounts, plans and models", "right": "Details", "center": "Overviews",
        "toggle_left": "Show or hide the left sidebar", "toggle_right": "Show or hide the right sidebar", "settings": "Settings",
        "reset_layout": "Reset layout", "search": "Search …", "providers": "Providers", "accounts": "Accounts", "account": "Account", "models": "Models", "plans": "Plans",
        "sb_left_main": "Providers", "sb_right_main": "Details", "sb_tab": "Showbox", "sb_setting_left": "Showbox tab left", "sb_setting_right": "Showbox tab right", "tab_cost": "Costs", "tab_usage": "Usage", "tab_budget": "Budget", "tab_compare": "Comparison",
        "select_hint": "Pick a provider, account or model on the left.", "loading": "Loading …", "empty": "No data", "unknown": "unknown",
        "q_measured": "measured", "q_derived": "derived", "q_estimated": "estimated", "q_unknown": "unknown", "q_observed": "observed",
        "firm": "Firm", "estimated": "Estimated", "unknown_events": "Unknown", "events": "Events", "period": "Period", "provider": "Provider",
        "sync_now": "Sync now", "synced": "As of", "never": "never synced", "offline": "Server unreachable – using the local copy",
        "age_warn": "Data older than 7 days (hint, not a stop)", "day": "Day", "month": "Month", "limit": "Limit", "used": "Used", "remaining": "Remaining",
        "window": "Window", "reset": "Reset", "state": "State", "mode": "Mode", "credit": "Remaining credit", "certain": "certain", "uncertain": "uncertain",
        "tasks": "Tasks", "succeeded": "succeeded", "success_rate": "Success rate", "cost_per_success": "Cost per success", "list_price": "List price /1M input",
        "no_credit": "No balance recorded", "prices": "Prices", "status": "Status", "error_prefix": "Error", "auth_hint": "Set the access key in the dashboard (field “Key”).",
        "at_least": "at least", "key_hint": "Key", "scope": "Scope", "s_ok": "ok", "s_warn": "warning", "s_exceeded": "limit reached", "m_warn": "warn only", "m_hard": "hard stop",
    },
}
TABS = ("cost", "usage", "budget", "compare")

_TEMPLATE = r"""<!DOCTYPE html>
<html lang="__LANG__">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<script>if (window.__tgNative) document.documentElement.classList.add("native");</script>
<title>TollGate · __TITLE__</title>
__FAMILY_CSS__
<link rel="stylesheet" href="/static/np/showbox.css"/>
<link rel="stylesheet" href="/static/np/showbox-family.css"/>
<style>
__NP_CSS__
:root { --brand:#e77745; --bg:var(--np-canvas); --panel:var(--np-surface); --hover:var(--np-hover); --line:var(--np-divider); --line2:var(--np-control-border);
  --fg:var(--np-text); --muted:var(--np-muted); --ok:var(--np-success); --warn:var(--np-warning); --bad:var(--np-danger); --np-focus:var(--brand);
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; color-scheme:dark; }
* { box-sizing:border-box; }
html,body { height:100%; }
body { margin:0; display:flex; flex-direction:column; background:var(--bg); color:var(--fg); font-family:var(--np-font); font-size:var(--np-body); line-height:1.4; overflow:hidden; }
:focus-visible { outline:2px solid var(--brand); outline-offset:2px; }
header { display:grid; grid-template-columns:minmax(190px,1fr) auto minmax(190px,1fr); align-items:center; gap:1rem; height:100px; align-content:center; row-gap:6px; padding:0 1.25rem; border-bottom:1px solid var(--line); background:rgba(18,19,22,.85); flex:none; }
.brand { display:flex; align-items:center; gap:.55rem; min-width:0; } .brand-mark { display:block; height:28px; width:auto; } .brand em { font-style:normal; color:var(--muted); }
.np-appbar-host { grid-column:2; grid-row:1; justify-self:center; display:flex; align-items:center; gap:4px; }
header .brand, header .header-right { grid-row:1; } header .header-right { grid-column:3; }
.family-name-row { grid-column:1 / -1; grid-row:2; justify-self:center; display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); width:min(680px,100%); gap:4px; }
.family-name-row button { min-width:0; height:25px; padding:0 3px; border:1px solid var(--line); border-radius:0; background:var(--panel); color:var(--fg); font-size:var(--text-sm,12px); cursor:pointer; }
.family-name-row button[aria-current="page"] { border-color:var(--tool-accent); }
.family-name-row button:focus-visible, .td-kiros-icon:focus-visible { outline:2px solid var(--fg); outline-offset:1px; }
.td-kiros-icon { display:grid; place-items:center; width:44px; height:44px; padding:0; border:0; background:transparent; cursor:pointer; }
.titlebar { display:flex; align-items:center; gap:.5rem; padding:.35rem .75rem; border-bottom:1px solid var(--line); background:var(--panel); flex:none; min-height:44px; }
.titlebar h1 { font-size:var(--np-heading); margin:0 auto 0 .35rem; font-weight:600; }
button,.btn { font:inherit; color:var(--fg); background:var(--panel); border:1px solid var(--line2); border-radius:0; min-height:32px; padding:.2rem .7rem; cursor:pointer; }
button:hover { background:var(--hover); } button[aria-pressed="true"] { border-color:var(--brand); }
.icon { width:36px; min-height:36px; padding:0; font-size:16px; line-height:1; }
.lang a { color:var(--muted); text-decoration:none; padding:.2rem .45rem; border:1px solid var(--line); } .lang a.on { color:var(--fg); border-color:var(--brand); }
details.settings { position:relative; } details.settings > summary { list-style:none; cursor:pointer; width:36px; height:36px; display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--line2); background:var(--panel); }
details.settings > summary::-webkit-details-marker { display:none; }
.settings-panel { position:absolute; right:0; top:calc(100% + 6px); z-index:40; background:var(--panel); border:1px solid var(--line2); padding:.75rem; display:grid; gap:.6rem; min-width:260px; box-shadow:0 12px 32px rgba(0,0,0,.35); }
.settings-panel label { display:flex; gap:.5rem; align-items:center; color:var(--muted); }
/* Family design 7bb627e45ec3: both side columns have the same fixed width of 292, no dragging. */
.body { --side:292px; flex:1; min-height:0; display:grid; grid-template-columns:var(--side) minmax(0,1fr) var(--side); }
.body.no-left { grid-template-columns:0 minmax(0,1fr) var(--side); } .body.no-right { grid-template-columns:var(--side) minmax(0,1fr) 0; } .body.no-left.no-right { grid-template-columns:0 minmax(0,1fr) 0; }
.body.no-left #left { display:none; } .body.no-right #right { display:none; }
#left { grid-column:1; } #center { grid-column:2; } #right { grid-column:3; }   /* explicit cells: a hidden pane must not shift the others */
aside td,aside th { padding:.25rem .3rem; overflow-wrap:anywhere; }
aside,main { min-width:0; overflow:auto; padding:.75rem; } aside { overflow-x:hidden; } aside { background:var(--panel); } main { background:var(--bg); }
h2 { font-size:var(--np-meta); text-transform:uppercase; letter-spacing:.06em; color:var(--muted); margin:.9rem 0 .35rem; }
input[type=search] { width:100%; font:inherit; color:var(--fg); background:var(--bg); border:1px solid var(--line2); padding:.35rem .5rem; border-radius:0; }
ul.tree { list-style:none; margin:0; padding:0; } ul.tree li > button.node { width:100%; text-align:left; border:0; background:transparent; padding:.3rem .4rem; min-height:30px; display:flex; gap:.4rem; justify-content:space-between; }
ul.tree li > button.node[aria-current="true"] { background:var(--hover); box-shadow:inset 2px 0 var(--brand); } ul.tree ul { list-style:none; margin:0 0 .3rem 1rem; padding:0; border-left:1px solid var(--line); }
.sub button.node { color:var(--muted); font-size:var(--np-meta); } .count { color:var(--muted); font-size:var(--np-meta); }
[role=tablist] { display:flex; gap:.25rem; border-bottom:1px solid var(--line); margin:-.75rem -.75rem .75rem; padding:.5rem .75rem 0; background:var(--panel); position:sticky; top:-.75rem; z-index:2; }
#tabs [role=tab] { border:1px solid transparent; border-bottom:0; background:transparent; padding:.4rem .8rem; display:flex; gap:.45rem; align-items:center; }
#tabs [role=tab][aria-selected=true] { background:var(--bg); border-color:var(--line2); border-top:2px solid var(--brand); }
.kbadge { font-family:var(--mono); font-size:11px; color:var(--muted); border:1px solid var(--line2); padding:0 .3rem; }
table { width:100%; border-collapse:collapse; font-size:var(--np-meta); } th,td { text-align:left; padding:.35rem .5rem; border-bottom:1px solid var(--line); vertical-align:top; } th { color:var(--muted); font-weight:500; } td.n,th.n { text-align:right; font-variant-numeric:tabular-nums; }
.q { display:inline-block; font-size:11px; padding:0 .4rem; border:1px solid var(--line2); color:var(--muted); } .q-measured,.q-derived,.q-observed { color:var(--ok); border-color:var(--ok); } .q-estimated { color:var(--warn); border-color:var(--warn); } .q-unknown { color:var(--muted); border-style:dashed; }
.bar { height:6px; background:var(--line); } .bar i { display:block; height:100%; background:var(--ok); } .bar.warn i { background:var(--warn); } .bar.exceeded i { background:var(--bad); }
.note { color:var(--muted); font-size:var(--np-meta); } .err { color:var(--bad); }
.card { border:1px solid var(--line); background:var(--panel); padding:.6rem .75rem; margin:.5rem 0; }
.sbtabs { display:grid; grid-template-columns:1fr 1fr; gap:0; margin:0 0 .6rem; } .sbtabs[hidden] { display:none; }
.sbtabs button { height:25px; border:1px solid var(--line2); border-radius:0; background:var(--panel); color:var(--muted); font:inherit; font-size:var(--np-meta); cursor:pointer; }
.sbtabs button[aria-selected="true"] { color:var(--fg); border-color:var(--brand); } .sbtabs button:focus-visible { outline:2px solid var(--fg); outline-offset:1px; }
.statusbar { flex:none; display:flex; gap:1rem; align-items:center; padding:.3rem .75rem; border-top:1px solid var(--line); background:var(--panel); font-size:var(--np-meta); color:var(--muted); flex-wrap:wrap; }
.statusbar .warn { color:var(--warn); } .statusbar .bad { color:var(--bad); } .statusbar .grow { margin-left:auto; }
@media (max-width:900px) { .body { grid-template-columns:0 minmax(0,1fr) 0; } #left,#right { display:none; } .body.over-left #left,.body.over-right #right { display:block; position:fixed; z-index:30; top:110px; bottom:34px; width:min(86vw,360px); } .body.over-left #left { left:0; } .body.over-right #right { right:0; } }
@media (prefers-reduced-motion:reduce) { * { transition:none !important; animation:none !important; } }
/* AppKit owns the Family header and window toolbar. The web and embed routes keep their own chrome. */
.native header, .native .tg-magnet-toggle, .native .titlebar .icon,
.native .settings > summary { display:none; }
.native { --np-focus:#edf0f4; --np-radius:5px; }
.native .titlebar { min-height:34px; padding:3px 16px; gap:4px; }
.native .titlebar h1 { font-size:13px; margin:0 auto 0 0; }
.native .lang { display:flex; gap:4px; }
.native .lang a, .native .dashboard-link, .native .statusbar button,
.native .settings-panel button, .native #panel button, .native #tabs button,
.native .sbtabs button {
  display:inline-flex; align-items:center; justify-content:center; box-sizing:border-box;
  min-height:25px; height:25px; padding:0 10px; border:1px solid var(--np-control-border);
  background:#25282e; color:var(--fg); border-radius:5px; font:500 12px var(--np-font);
  text-decoration:none; white-space:nowrap; cursor:pointer;
}
.dashboard-link { display:none; }
.native .dashboard-link { margin-right:12px; }
.native .statusbar button, .native .settings-panel button, .native #panel button { height:28px; }
.native :is(.lang a,.dashboard-link,button:not(.node)):hover:not(:disabled) { background:#353940; }
.native .lang a.on, .native #tabs button[aria-selected=true],
.native .sbtabs button[aria-selected=true], .native #panel button[aria-pressed=true],
.native ul.tree li > button.node[aria-current=true] {
  border-color:var(--brand); background:#483630; font-weight:700; color:#fff;
}
.native ul.tree li > button.node[aria-current=true] { box-shadow:inset 3px 0 var(--brand); }
.native #panel button { margin-right:4px; }
.native button:disabled { opacity:.45; cursor:default; }
.native .settings-panel { top:15px; right:0; width:290px; }
.native input:not([type=checkbox]) { height:25px; border:1px solid var(--line2); border-radius:5px;
  padding:0 7px; color:var(--fg); background:var(--bg); font:13px var(--np-font); min-width:0; }
.native .body { position:relative; }
.native :is(aside,main) { grid-row:1; padding:0 16px 16px; font-size:13px; }
.native .body:not(.no-left) #center { margin-left:1px; }
.native .body:not(.no-right) #center { margin-right:1px; }
.native #left { box-shadow:1px 0 var(--line); }
.native #right { box-shadow:-1px 0 var(--line); }
.native :is(#tabs,.sbtabs) { height:34px; padding:4px 0; margin:0 0 8px; top:0; gap:4px; border:0; }
.native #tabs { background:var(--bg); }
.native :is(#sbTabsleft,#sbTabsright) { gap:0; }
.native .sbtabs button { height:26px; }
.native .sbtabs button:first-child { border-radius:5px 0 0 5px; }
.native .sbtabs button:last-child { border-radius:0 5px 5px 0; }
.native .sbtabs[hidden] + div { padding-top:12px; }
.native ul.tree { margin-top:8px; }
.native ul.tree li > button.node { min-height:29px; margin-bottom:5px; align-items:center; overflow-wrap:anywhere; }
.native ul.tree li > button.node:not([aria-current=true]):hover { background:#353940; }
.native .count { flex:none; }
.native #detail { overflow-wrap:anywhere; }
.native .showbox-button { min-height:26px; }
.native .statusbar { padding:3px 16px; gap:8px; }
.native .body.over-left #left, .native .body.over-right #right {
  display:block; position:absolute; z-index:5; inset:0 auto 0 0; width:var(--side); grid-column:1 / -1;
}
.native .body.over-right #right { left:auto; right:0; }
</style>
</head>
<body class="np-ui" data-workspace data-showbox-base="__SHOWBOX_BASE__">
__HEADER__
<div class="titlebar" role="toolbar" aria-label="__TITLE__">
  <button type="button" class="icon" id="toggleLeft" aria-pressed="true" aria-controls="left" title="__TOGGLE_LEFT__" aria-label="__TOGGLE_LEFT__">&#9703;</button>
  <h1>__TITLE__</h1>
  <a class="dashboard-link" href="/dashboard?embed=1">__DASHBOARD__</a>
  <nav class="lang" aria-label="Language"><a href="?lang=de__EMB__" class="__DE_ON__" hreflang="de">DE</a> <a href="?lang=en__EMB__" class="__EN_ON__" hreflang="en">EN</a></nav>
  <details class="settings" id="settings"><summary aria-label="__SETTINGS__" title="__SETTINGS__">&#9881;</summary>
    <div class="settings-panel"><button type="button" id="resetLayout">__RESET_LAYOUT__</button>
      <label><input type="checkbox" id="sbToggleleft"/> __SB_SETTING_LEFT__</label><label><input type="checkbox" id="sbToggleright"/> __SB_SETTING_RIGHT__</label>
      <label>__KEY__ <input id="apiKey" type="password" autocomplete="off" placeholder="desk"/></label><p class="note">__AUTH_HINT__</p></div></details>
  <button type="button" class="icon" id="toggleRight" aria-pressed="true" aria-controls="right" title="__TOGGLE_RIGHT__" aria-label="__TOGGLE_RIGHT__">&#9704;</button>
</div>
<div class="body" id="body">
  <aside id="left" aria-label="__LEFT__">
    <div class="sbtabs" role="tablist" aria-label="Showbox" id="sbTabsleft"><button type="button" role="tab" id="sbMainleft" aria-controls="sbPaneMainleft" aria-selected="true">__SB_LEFT_MAIN__</button><button type="button" role="tab" id="sbShowleft" aria-controls="sbPaneShowleft" aria-selected="false" tabindex="-1">__SB_TAB__</button></div>
    <div id="sbPaneMainleft" role="tabpanel"><input type="search" id="filter" placeholder="__SEARCH__" aria-label="__SEARCH__"/><div id="tree"><p class="note">__LOADING__</p></div></div>
    <div id="sbPaneShowleft" role="tabpanel" hidden><div id="sbHostleft"></div></div></aside>
  <main id="center" aria-label="__CENTER__">
    <div role="tablist" aria-label="__CENTER__" id="tabs">__TABS__</div>
    <section id="panel" role="tabpanel" tabindex="0"><p class="note">__LOADING__</p></section>
  </main>
  <aside id="right" aria-label="__RIGHT__">
    <div class="sbtabs" role="tablist" aria-label="Showbox" id="sbTabsright"><button type="button" role="tab" id="sbMainright" aria-controls="sbPaneMainright" aria-selected="true">__SB_RIGHT_MAIN__</button><button type="button" role="tab" id="sbShowright" aria-controls="sbPaneShowright" aria-selected="false" tabindex="-1">__SB_TAB__</button></div>
    <div id="sbPaneMainright" role="tabpanel"><div id="detail"><p class="note">__SELECT_HINT__</p></div></div>
    <div id="sbPaneShowright" role="tabpanel" hidden><div id="sbHostright"></div></div></aside>
</div>
<footer class="statusbar" role="status" aria-live="polite"><span id="stSync">__LOADING__</span><span id="stCounts"></span><span id="stWarn"></span>
  <span class="grow"></span><button type="button" id="syncNow">__SYNC_NOW__</button></footer>
__BRIDGE__
__MODULE__
<script type="module">
import {mountSideShowboxes} from "/static/np/tollgate-showbox.js";
mountSideShowboxes(document.body);
</script>
<script>
const T = __T__;
const TABS = __TAB_IDS__;
__LOGIC__
</script>
</body></html>
"""

# Pure logic: layout state + formatting. Kept free of DOM access so node can test it (tests/test_workspace_ui.py).
LOGIC_PURE = r"""
const LS_KEY = "tollgate.workspace.v1";
const LAYOUT_DEFAULT = {leftVisible:true, rightVisible:true, tab:"cost", selected:null, group:"day"};
function normLayout(raw){
  const o = Object.assign({}, LAYOUT_DEFAULT);
  if (!raw || typeof raw !== "object") return o;
  if (typeof raw.leftVisible === "boolean") o.leftVisible = raw.leftVisible;
  if (typeof raw.rightVisible === "boolean") o.rightVisible = raw.rightVisible;
  if (TABS.indexOf(raw.tab) >= 0) o.tab = raw.tab;
  if (raw.group === "day" || raw.group === "month") o.group = raw.group;
  if (raw.selected && typeof raw.selected === "object" && ["provider","account","model"].indexOf(raw.selected.type) >= 0 && typeof raw.selected.id === "string" && raw.selected.id.length < 200) o.selected = {type:raw.selected.type, id:raw.selected.id};
  return o;
}
function loadLayout(store){ try { return normLayout(JSON.parse(store.getItem(LS_KEY))); } catch (_) { return normLayout(null); } }
function saveLayout(store, st){ try { store.setItem(LS_KEY, JSON.stringify(st)); return true; } catch (_) { return false; } }
function fmtUsd(micro){ if (micro === null || micro === undefined) return T.unknown; const d = Math.abs(micro) / 1e6; const body = d >= 1 ? d.toFixed(2) : d.toFixed(6).replace(/0+$/, "").replace(/\.$/, ".00"); return (micro < 0 ? "-" : "") + "$" + (body === "0" ? "0.00" : body); }
// 292 pt per sidebar plus a divider and a 670 pt center, as in FamilyShell.
function fitPanels(width, state){
  const left = state.leftVisible && width >= 963;
  const right = state.rightVisible && width >= (left ? 1256 : 963);
  return {left, right};
}
function isNarrow(){ return typeof matchMedia === "function" && matchMedia("(max-width:900px)").matches; }
function qualityLabel(q){ return T["q_" + q] || q; }
function ageText(s){ if (s === null || s === undefined) return T.never; if (s < 90) return s + " s"; if (s < 5400) return Math.round(s/60) + " min"; if (s < 129600) return Math.round(s/3600) + " h"; return Math.round(s/86400) + " d"; }
function nextTab(cur, dir){ const i = TABS.indexOf(cur); return TABS[(i + dir + TABS.length) % TABS.length]; }
"""

LOGIC_DOM = r"""
const $ = (id) => document.getElementById(id);
function h(tag, attrs, ...kids){ const e = document.createElement(tag); for (const k in (attrs||{})) { if (k === "class") e.className = attrs[k]; else if (k.startsWith("on")) e.addEventListener(k.slice(2), attrs[k]); else if (attrs[k] !== null && attrs[k] !== undefined) e.setAttribute(k, attrs[k]); }
  for (const c of kids.flat()) { if (c === null || c === undefined || c === false) continue; e.appendChild(typeof c === "object" ? c : document.createTextNode(String(c))); } return e; }
let st = loadLayout(localStorage);
const persist = () => saveLayout(localStorage, st);
function keyHeader(){ const k = (localStorage.getItem("tollgate_api_key") || "").trim(); return k ? {"X-Consumer-Key": k} : {}; }
async function api(path, opt){ const r = await fetch(path, Object.assign({headers: keyHeader(), cache:"no-store"}, opt||{})); if (!r.ok) { const e = new Error(T.error_prefix + " " + r.status); e.status = r.status; throw e; } return r.json(); }
function chip(q){ return h("span", {class:"q q-" + q}, qualityLabel(q)); }
function applyLayout(){
  const b = $("body");
  const fit = window.__tgNative ? fitPanels(b.clientWidth, st) :
    {left: !isNarrow() && st.leftVisible, right: !isNarrow() && st.rightVisible};
  for (const side of ["left","right"]) {
    b.classList.toggle("no-" + side, !fit[side]);
    const shown = fit[side] || b.classList.contains("over-" + side);
    $(side === "left" ? "toggleLeft" : "toggleRight").setAttribute("aria-pressed", String(shown));
  }
}
function wireLayout(){
  const b = $("body");
  const dismiss = () => { b.classList.remove("over-left","over-right"); applyLayout(); };
  function toggle(side){
    const wasOpen = b.classList.contains("over-" + side);
    dismiss();
    if (wasOpen) return;
    const key = side + "Visible";
    const fits = window.__tgNative ? fitPanels(b.clientWidth, {...st, [key]: true})[side] : !isNarrow();
    if (fits) { st[key] = !st[key]; persist(); }
    else b.classList.add("over-" + side);
    applyLayout();
  }
  $("toggleLeft").onclick = () => toggle("left");
  $("toggleRight").onclick = () => toggle("right");
  window.addEventListener("resize", dismiss);
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") { $("settings").open = false; dismiss(); }
  });
  document.addEventListener("pointerdown", e => {
    if (!$("settings").contains(e.target)) $("settings").open = false;
    if (!e.target.closest("aside, .titlebar") && b.matches(".over-left,.over-right")) dismiss();
  });
  $("resetLayout").onclick = () => { st = normLayout(null); $("settings").open = false; dismiss(); persist(); renderAll(); };
  $("apiKey").value = localStorage.getItem("tollgate_api_key") || "";
  $("apiKey").addEventListener("change", e => { try { localStorage.setItem("tollgate_api_key", e.target.value.trim()); } catch (_) {} renderAll(); });
}
let data = {models:[], accounts:[], status:null};
function selMatch(type, id){ return st.selected && st.selected.type === type && st.selected.id === id; }
function select(type, id){
  if (window.__tgNative) {
    const b = $("body");
    b.classList.remove("over-left");
    if (b.classList.contains("no-right")) b.classList.add("over-right");
    $("sbMainright").click();
    applyLayout();
  }
  st.selected = {type, id}; persist(); renderTree(); renderDetail(); renderPanel(); document.dispatchEvent(new Event("tollgate:select"));
}
function renderTree(){
  const q = ($("filter").value || "").toLowerCase();
  const byProv = {};
  data.models.forEach(m => { (byProv[m.provider_id] = byProv[m.provider_id] || {models:[], accounts:[]}).models.push(m); });
  data.accounts.forEach(a => { (byProv[a.provider_id] = byProv[a.provider_id] || {models:[], accounts:[]}).accounts.push(a); });
  const ul = h("ul", {class:"tree"});
  Object.keys(byProv).sort().filter(p => !q || p.toLowerCase().includes(q) || byProv[p].models.some(m => m.model_id.toLowerCase().includes(q)) || byProv[p].accounts.some(a => a.account_id.toLowerCase().includes(q))).forEach(p => {
    const g = byProv[p], sub = h("ul", {class:"sub"});
    g.accounts.forEach(a => sub.appendChild(h("li", {}, h("button", {class:"node", type:"button", "aria-current": selMatch("account", a.account_id), onclick:() => select("account", a.account_id)}, T.account + ": " + a.account_id, h("span", {class:"count"}, a.plan ? a.plan.plan_id : a.access_kind)))));
    g.models.filter(m => !q || p.toLowerCase().includes(q) || m.model_id.toLowerCase().includes(q)).slice(0, 60).forEach(m => sub.appendChild(h("li", {}, h("button", {class:"node", type:"button", "aria-current": selMatch("model", p + "|" + m.model_id), onclick:() => select("model", p + "|" + m.model_id)}, m.model_id, h("span", {class:"count"}, m.status === "unknown" ? "?" : "")))));
    ul.appendChild(h("li", {}, h("button", {class:"node", type:"button", "aria-current": selMatch("provider", p), onclick:() => select("provider", p)}, p, h("span", {class:"count"}, g.models.length + " " + T.models.toLowerCase())), sub));
  });
  $("tree").replaceChildren(ul.children.length ? ul : h("p", {class:"note"}, T.empty));
}
function table(head, rows){ return h("table", {}, h("thead", {}, h("tr", {}, head.map(c => h("th", {class: c.n ? "n" : ""}, c.t)))), h("tbody", {}, rows.map(r => h("tr", {}, r.map((c, i) => h("td", {class: head[i].n ? "n" : ""}, c)))))); }
async function renderDetail(){
  const d = $("detail"), s = st.selected;
  if (!s) { d.replaceChildren(h("p", {class:"note"}, T.select_hint)); return; }
  d.replaceChildren(h("p", {class:"note"}, T.loading));
  try {
    const parts = [h("h2", {}, s.type === "account" ? T.accounts : (s.type === "model" ? T.models : T.providers)), h("div", {}, s.id.replace("|", " / "))];
    if (s.type === "account") {
      const a = data.accounts.find(x => x.account_id === s.id);
      if (a) { parts.push(h("div", {class:"card"}, h("div", {}, a.provider_id + " · " + a.access_kind), a.plan ? h("div", {class:"note"}, a.plan.plan_id + " " + (a.plan.price_amount || T.unknown) + " " + (a.plan.currency || "")) : null, h("div", {class:"note"}, (a.credential.ref || "–") + " · " + (a.credential.present === true ? "✓" : a.credential.present === false ? "✗" : "?")))); }
      const c = await api("/v1/accounting/credit/" + encodeURIComponent(s.id));
      parts.push(h("h2", {}, T.credit));
      parts.push(c.known ? h("div", {class:"card"}, h("div", {}, fmtUsd(c.remaining_microusd), " ", chip(c.snapshot_quality), " ", h("span", {class:"q " + (c.certain ? "q-measured" : "q-estimated")}, c.certain ? T.certain : T.uncertain)),
        c.remaining_lower_microusd !== c.remaining_microusd ? h("div", {class:"note"}, T.at_least + " " + fmtUsd(c.remaining_lower_microusd)) : null, h("div", {class:"note"}, c.as_of)) : h("p", {class:"note"}, T.no_credit));
      if (a) parts.push(...await quotaBlock(a.provider_id));
    } else {
      const prov = s.type === "model" ? s.id.split("|")[0] : s.id, model = s.type === "model" ? s.id.split("|").slice(1).join("|") : null;
      const prices = await api("/v1/provider-data/prices?provider=" + encodeURIComponent(prov) + (model ? "&model=" + encodeURIComponent(model) : ""));
      parts.push(h("h2", {}, T.prices));
      parts.push(prices.length ? table([{t:T.models}, {t:"", }, {t:"$", n:true}, {t:""}, {t:T.status}], prices.slice(0, 80).map(p => [p.model_id, p.component + (p.variant ? " (" + p.variant + ")" : ""), p.amount === null ? T.unknown : p.amount, p.unit || "", chip(p.status === "official" ? "measured" : p.status === "unknown" ? "unknown" : "estimated")])) : h("p", {class:"note"}, T.empty));
      parts.push(...await quotaBlock(prov));
    }
    d.replaceChildren(...parts);
  } catch (e) { d.replaceChildren(h("p", {class:"err"}, e.message), e.status === 401 ? h("p", {class:"note"}, T.auth_hint) : null); }
}
async function quotaBlock(prov){
  const q = await api("/v1/accounting/quota/" + encodeURIComponent(prov));
  if (!q.length) return [];
  return [h("h2", {}, T.limit), table([{t:T.limit}, {t:T.window}, {t:T.used, n:true}, {t:T.remaining, n:true}, {t:T.reset}], q.map(x => [x.metric + " " + x.limit, x.window || T.unknown, x.used === null ? T.unknown : x.used, x.remaining === null ? T.unknown : x.remaining, x.reset_rule || T.unknown]))];
}
const PANELS = {
  async cost(){
    const rows = await api("/v1/accounting/report/history?group=" + st.group + (st.selected && st.selected.type !== "model" && st.selected.type !== "account" ? "&provider=" + encodeURIComponent(st.selected.id) : ""));
    const sw = h("div", {}, ["day","month"].map(g => h("button", {type:"button", "aria-pressed": String(st.group === g), onclick:() => { st.group = g; persist(); renderPanel(); }}, T[g])), " ");
    return [sw, rows.length ? table([{t:T.period}, {t:T.provider}, {t:T.events, n:true}, {t:T.firm, n:true}, {t:T.estimated, n:true}, {t:T.unknown_events, n:true}],
      rows.map(r => [r.period, r.provider, r.events, fmtUsd(r.firm_microusd), r.estimated_microusd ? fmtUsd(r.estimated_microusd) : "–", r.unknown_events ? r.unknown_events + (r.unknown_floor_microusd ? " (" + T.at_least + " " + fmtUsd(r.unknown_floor_microusd) + ")" : "") : "–"])) : h("p", {class:"note"}, T.empty),
      h("p", {class:"note"}, [chip("derived"), " ", chip("estimated"), " ", chip("unknown")])];
  },
  async usage(){
    const accts = data.accounts.length ? data.accounts : [];
    const out = [];
    for (const a of accts) { try { const c = await api("/v1/accounting/credit/" + encodeURIComponent(a.account_id)); out.push(h("div", {class:"card"}, h("strong", {}, a.account_id), " · ", c.known ? [fmtUsd(c.remaining_microusd), " ", h("span", {class:"q " + (c.certain ? "q-measured" : "q-estimated")}, c.certain ? T.certain : T.uncertain)] : T.no_credit)); } catch (e) { out.push(h("p", {class:"err"}, e.message)); } }
    const prov = st.selected ? (st.selected.type === "model" ? st.selected.id.split("|")[0] : (st.selected.type === "provider" ? st.selected.id : (data.accounts.find(x => x.account_id === st.selected.id) || {}).provider_id)) : null;
    if (prov) out.push(h("h2", {}, prov), ...await quotaBlock(prov));
    return out.length ? out : [h("p", {class:"note"}, T.select_hint)];
  },
  async budget(){
    const rows = await api("/v1/accounting/budget");
    return rows.length ? [table([{t:T.scope}, {t:T.window}, {t:T.limit, n:true}, {t:T.used, n:true}, {t:T.state}, {t:T.mode}], rows.map(r => [r.scope + (r.scope_id ? ":" + r.scope_id : ""), r.window, fmtUsd(r.limit_microusd),
      h("div", {}, fmtUsd(r.used_at_least_microusd) + (r.unknown_events ? " + ? (" + r.unknown_events + ")" : ""), h("div", {class:"bar " + r.state}, h("i", {style:"width:" + Math.min(100, Math.round(100 * r.used_at_least_microusd / Math.max(1, r.limit_microusd))) + "%"}))), T["s_" + r.state] || r.state, T["m_" + r.mode] || r.mode]))] : [h("p", {class:"note"}, T.empty)];
  },
  async compare(){
    const [prov, tasks] = await Promise.all([api("/v1/accounting/report/providers"), api("/v1/accounting/report/per-task")]);
    return [prov.length ? table([{t:T.provider}, {t:T.events, n:true}, {t:T.firm, n:true}, {t:T.unknown_events, n:true}, {t:T.list_price}], prov.map(p => [p.provider, p.events, fmtUsd(p.firm_microusd), p.unknown_events || "–", p.list_input_per_1M_usd ? "$" + p.list_input_per_1M_usd.min + " – $" + p.list_input_per_1M_usd.max : T.unknown])) : h("p", {class:"note"}, T.empty),
      h("h2", {}, T.cost_per_success), tasks.length ? table([{t:T.provider}, {t:T.tasks, n:true}, {t:T.succeeded, n:true}, {t:T.success_rate, n:true}, {t:T.cost_per_success, n:true}], tasks.map(t => [t.provider + " / " + t.model, t.tasks, t.succeeded, t.success_rate === null ? T.unknown : Math.round(t.success_rate * 100) + " %", fmtUsd(t.cost_per_success_microusd)])) : h("p", {class:"note"}, T.empty)];
  },
};
async function renderPanel(){
  const p = $("panel"); p.setAttribute("aria-labelledby", "tab-" + st.tab);
  document.querySelectorAll("#tabs [role=tab]").forEach(t => { const on = t.dataset.tab === st.tab; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; });
  p.replaceChildren(h("p", {class:"note"}, T.loading));
  try { p.replaceChildren(...await PANELS[st.tab]()); } catch (e) { p.replaceChildren(h("p", {class:"err"}, e.message), e.status === 401 ? h("p", {class:"note"}, T.auth_hint) : null); }
}
async function renderStatus(){
  try {
    const s = await api("/v1/provider-data/status");
    data.status = s;
    $("stSync").textContent = T.synced + ": " + (s.synced ? ageText(s.age_s) : T.never) + (s.last_error ? " · " + s.last_error : "");
    $("stSync").className = s.consecutive_failures ? "bad" : "";
    $("stCounts").textContent = s.models + " " + T.models.toLowerCase() + " · " + s.prices + " " + T.prices.toLowerCase() + " · rev " + s.rev;
    $("stWarn").textContent = s.consecutive_failures ? T.offline : (s.stale_warning && s.synced ? T.age_warn : "");
    $("stWarn").className = s.consecutive_failures ? "bad" : "warn";
  } catch (e) { $("stSync").textContent = e.message; $("stSync").className = "bad"; }
}
async function loadData(){
  try { data.models = await api("/v1/provider-data/models"); } catch (_) { data.models = []; }
  try { data.accounts = await api("/v1/accounting/accounts"); } catch (_) { data.accounts = []; }
}
async function renderAll(){ await loadData(); renderTree(); await Promise.all([renderStatus(), renderDetail(), renderPanel()]); }
function wireTabs(){
  document.querySelectorAll("#tabs [role=tab]").forEach(t => { t.addEventListener("click", () => { st.tab = t.dataset.tab; persist(); renderPanel(); });
    t.addEventListener("keydown", ev => { const d = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0; if (!d) return; ev.preventDefault(); st.tab = nextTab(st.tab, d); persist(); renderPanel(); document.querySelector('[data-tab="' + st.tab + '"]').focus(); }); });
  document.addEventListener("keydown", ev => { if (!ev.altKey || ev.ctrlKey || ev.metaKey) return; const i = parseInt(ev.key, 10); if (i >= 1 && i <= TABS.length) { ev.preventDefault(); st.tab = TABS[i - 1]; persist(); renderPanel(); } });
  $("filter").addEventListener("input", renderTree);
  $("syncNow").onclick = async () => { $("syncNow").disabled = true; try { await api("/v1/provider-data/sync", {method:"POST"}); } catch (e) { $("stSync").textContent = e.message; } $("syncNow").disabled = false; renderAll(); };
}
window.addEventListener("DOMContentLoaded", () => { wireLayout(); wireTabs(); applyLayout(); renderAll(); setInterval(renderStatus, 60000); });
"""


# Showbox feed (family design, work plan 7bb627e45ec3): the same public server as ThreadDesk. An empty
# TOLLGATE_SHOWBOX_BASE_URL switches the tabs off; nothing is requested until a Showbox tab is selected.
DEFAULT_SHOWBOX_BASE_URL = "https://v2202608211799501333.goodsrv.de/showbox/v1/"


def showbox_base_url() -> str:
    import os
    from html import escape

    return escape(os.environ.get("TOLLGATE_SHOWBOX_BASE_URL", DEFAULT_SHOWBOX_BASE_URL).strip(), quote=True)


def workspace_html(language: str = i18n.DEFAULT_LANGUAGE, *, embedded: bool = False) -> str:
    code = i18n.normalise(language)
    t = LABELS.get(code, LABELS["de"])
    # Embedded in the KiraBridge window: the native host already shows the family header (as with the dashboard's embed=1).
    header = "" if embedded else _FAMILY_HEADER.replace("{{ui.brand}}", i18n.translate("ui.brand", code, i18n.PLAIN)) + "</header>"
    tabs = "".join(
        f'<button type="button" role="tab" id="tab-{x}" data-tab="{x}" aria-controls="panel" aria-selected="false" tabindex="-1">'
        f'{t["tab_" + x]}<span class="kbadge" title="Alt+{i + 1}" aria-hidden="true">K{i + 1}</span></button>'
        for i, x in enumerate(TABS)
    )
    # The bridge carries catalog placeholders (Magnet toggle texts); this page has no catalog pass of its own.
    bridge = _FAMILY_BRIDGE
    for key in ("ui.magnet.on", "ui.magnet.off"):
        bridge = bridge.replace("{{" + key + "}}", i18n.translate(key, code, i18n.PLAIN))
    out = _TEMPLATE
    repl = {
        "__LANG__": code, "__FAMILY_CSS__": "" if embedded else _FAMILY_CSS, "__HEADER__": header, "__BRIDGE__": "" if embedded else bridge, "__MODULE__": "" if embedded else _FAMILY_MODULE, "__TABS__": tabs,
        "__EMB__": "&amp;embed=1" if embedded else "", "__DE_ON__": "on" if code == "de" else "", "__EN_ON__": "on" if code == "en" else "",
        "__DASHBOARD__": "Dashboard", "__TITLE__": t["title"], "__LEFT__": t["left"], "__RIGHT__": t["right"], "__CENTER__": t["center"], "__TOGGLE_LEFT__": t["toggle_left"], "__TOGGLE_RIGHT__": t["toggle_right"],
        "__SETTINGS__": t["settings"], "__RESET_LAYOUT__": t["reset_layout"], "__SEARCH__": t["search"], "__LOADING__": t["loading"], "__SELECT_HINT__": t["select_hint"],
        "__SYNC_NOW__": t["sync_now"], "__AUTH_HINT__": t["auth_hint"], "__KEY__": "Key" if code == "en" else "Schlüssel", "__SB_LEFT_MAIN__": t["sb_left_main"], "__SB_RIGHT_MAIN__": t["sb_right_main"], "__SB_TAB__": t["sb_tab"], "__SB_SETTING_LEFT__": t["sb_setting_left"], "__SB_SETTING_RIGHT__": t["sb_setting_right"], "__SHOWBOX_BASE__": "" if embedded else showbox_base_url(),
        "__TAB_IDS__": json.dumps(list(TABS)), "__LOGIC__": LOGIC_PURE + LOGIC_DOM,
    }
    for k, v in repl.items():
        out = out.replace(k, v)
    out = out.replace("__T__", json.dumps(t, ensure_ascii=False).replace("</", "<\\/"))
    return out.replace("__NP_CSS__", files("tollgate").joinpath("static/np/networkpunkt.css").read_text(encoding="utf-8"))

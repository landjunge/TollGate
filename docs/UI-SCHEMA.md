# TollGate UI schema

This is the implementation contract for the TollGate dashboard in a browser and in the macOS development host. [Workflow control](WORKFLOW-CONTROL.md) defines which budget and stop actions the product can enforce.

## Current shell and routes

| Area | Owner and behavior |
| --- | --- |
| Native window | AppKit owns a standard titled, resizable window (`800 × 600` requested content, `820 × 620` minimum window size). One `WKWebView` fills the content and loads `/dashboard` on its confirmed Python child's exact `127.0.0.1` origin and port. The native bridge accepts catalog IDs for family switching. Close hides the window and preserves the owned backend and state. [AppKit host](../native/macos/main.swift) · [Native lifecycle](../native/macos/README.md) |
| Native startup | If another native TollGate backend holds the selected data directory, the new window shows a localised startup message and keeps its owned dashboard origin unset. The running backend retains its data, port and session. [Native lifecycle](../native/macos/README.md) |
| Browser entry | FastAPI serves `/dashboard` with the same HTML, CSS and JavaScript as the native host. Language accepts `?lang=` then a cookie then browser preference. Copy mode accepts `?mode=` then a cookie, with plain wording as the default. [Dashboard endpoint](../src/tollgate/server_v1.py#L666) |
| Embedded entry | A host with its own origin-bound WebView may load `/dashboard?embed=1` as its main document. The host supplies one family header. TollGate groups its five destinations, status and More tools in a single workspace toolbar. At ≤720 px, the destinations remain on one independently scrollable row, with status and More tools below. Language and wording links carry the opt-in forward. [Dashboard template](../src/tollgate/dashboard_html.py) |
| Web frame | The DOM owns a 100 px sticky header (family design d08b73529010, #810) with the original wordmark, five centered 44 × 44 px family targets plus the KirOS icon, a six-name row below them ([`tollgate-family-row.js`](../src/tollgate/static/np/tollgate-family-row.js); KirOS has no native switch target yet and reports that honestly), and a 44 × 44 px More tools disclosure. Below it, a horizontal navigation row leads to an independently rendered main view with a `1040px` CSS maximum width. The header compacts at ≤760 px, and navigation scrolls horizontally at ≤720 px. [Dashboard template](../src/tollgate/dashboard_html.py) · [Family app bar](../src/tollgate/static/np/networkpunkt-appbar.css) |
| Views | `#overview` is the default. `#agents`, `#providers`, `#prove` and `#audit` share the same document. `hashchange` shows the matching section and marks the active link. Agent limits open within the corresponding card, with at most one editor open. Provider detail appears beneath the table. [Navigation](../src/tollgate/dashboard_html.py) · [Limit editor](../src/tollgate/dashboard_html.py) · [Provider detail](../src/tollgate/dashboard_html.py) |

## Current controls and focus

| Role | Size, selection and behavior |
| --- | --- |
| Navigation and options | The active link has an orange full border. Links and compact actions have a 32 px minimum, and the More tools disclosure is a native HTML `summary`. Escape closes it and returns focus to the summary. It contains language, copy mode, setup and consumer-key entry. [Control rules](../src/tollgate/dashboard_html.py) · [Disclosure](../src/tollgate/dashboard_html.py) · [Escape handling](../src/tollgate/dashboard_html.py) |
| Primary and secondary actions | Standard buttons use a 40 px minimum, filled primary and bordered `ghost` roles. Buttons and navigation/language links use a 44 px minimum under a coarse pointer. Save limits and cancel are distinct buttons. Freeze, simulation/certificate and audit filters retain their dedicated roles. [Controls](../src/tollgate/dashboard_html.py) · [Views](../src/tollgate/dashboard_html.py) |
| Form and status | Limit inputs are numeric with field-specific increments. The later field rule sets a 40 px minimum, including under a coarse pointer. The main form grid is three columns, two at ≤700 px and one at ≤480 px. Status badges use semantic colors. Cards use a neutral frame and active navigation uses the orange contour. [Form CSS](../src/tollgate/dashboard_html.py) · [Agent fields](../src/tollgate/dashboard_html.py) |
| Tokens and focus | The local NetzwerkPunkt baseline supplies 14 px body type, square control corners and status roles. TollGate adds its own orange active/control color. Keyboard focus is a 2 px outline with a 3 px offset, with a shared foreground outline in the family row. [Shared CSS](../src/tollgate/static/np/networkpunkt.css) · [Dashboard overrides](../src/tollgate/dashboard_html.py) |

The embedded document omits the TollGate wordmark, family navigation and native
family-switch script. Load it directly from the confirmed TollGate loopback origin
and retain that WebView and its data store when switching products if the host
needs to preserve the active view and in-progress UI state. TollGate's same-origin
requests, authentication, storage keys and session behavior are shared with the
standalone dashboard. The embedded response denies browser frames
(`frame-ancestors 'none'` and `X-Frame-Options: DENY`). The standalone AppKit
host continues to load `/dashboard`. [Native lifecycle](../native/macos/README.md)

## Accounts shown in the Family workspace

In the standalone dashboard, **Agents → Show in KiraBridge** lets an authenticated
TollGate consumer select K1, K2 or K3 on each visible account. The controls are
independent. TollGate stores the selections in its own data workspace. A
consumer sees and edits their current enrolled account. A TollGate administrator
can select active enrolled accounts in that same workspace. Account permissions
and budget policy retain their existing controls.

The Family read contract uses the existing TollGate Consumer authentication.
The host must use an authenticated connection to the exact TollGate owner.

| Route | Contract |
| --- | --- |
| `GET /v1/family/markers` | `tollgate.family-markers.v1` with authorized account IDs, labels and markers. |
| `PUT /v1/family/markers/{consumer_id}/{marker}` | Sets one marker with `{"selected": true}` or `{"selected": false}` and returns that account's current markers. |
| `GET /v1/family/views/{marker}` | `tollgate.family-budget.v1` with the selected marker and matching authorized accounts. Cash balance stays unavailable without a confirmed account-level observation. |

The view reports recorded daily calls, tokens and spend with date and
observation time. Older day data is stale, absent data is empty, and unreadable
data is unavailable. The remaining TollGate daily budget has its own field
separate from provider balance. Applicable providers respect the existing
consumer policy and its enabled settings. Positive estimates reuse TollGate's
catalog or its existing budget estimator, with currency, unit and any recorded
date. The view reads local TollGate data and performs no provider calls.

The existing embedded pilot in a private test home uses the full dashboard.
The separate Family view requires an attachment contract for the configured
TollGate owner before existing production data can be displayed there.

## Agent Authority alignment

The [Agent Authority reference](https://github.com/landjunge/AgentAuthority/blob/0b27b01df5a6f0da19e5ad4424449a8134b26aac/docs/native-macos-20261012/native-dark.png) and [its native controls](https://github.com/landjunge/AgentAuthority/blob/0b27b01df5a6f0da19e5ad4424449a8134b26aac/native/macos/Sources/AgentAuthorityMac/Theme.swift) set the family target. ThreadDesk decisions are Big Plan `cd7aae5362cd`, `eb87628ca009` and TollGate Arbeiten `0c094afbe3dc`, `3c200d6c4c69`.

| Target | Current gap |
| --- | --- |
| One desktop shell, with left navigation and right context independently collapsible and resizable. A 64-point family row and five 44-point product buttons sit above the workspace. The family-basis widths are 176–220 / ≥670 / 292–370 logical pixels, with the center taking priority when tight. | A shared host can supply the family row through the embedded entry. Standalone TollGate supplies its own family row. TollGate uses a horizontal view menu and in-content provider and agent details. |
| Expose the current destination and provider selection to the keyboard and assistive technology. Use a safe default for an invalid route. | Active navigation is CSS-only. Unknown hashes hide every view. The provider table row handles only a click and has no focusable detail action. [Selection and routing](../src/tollgate/dashboard_html.py) |
| Keep focus, explicit labels and DE/EN consistent with each control's role. Keep the TollGate active contour and compact controls where the shared decision applies. | The consumer-key field is a text input without a linked label. Budget fields have visually separate labels without programmatic association. Opening the limit editor sets its button text to English `Hide`, including in DE. [Field and editor sources](../src/tollgate/dashboard_html.py) |

Protect/Route/Prove, provider health and audit remain TollGate workflows. Continue to enforce existing authorization and truthfully distinguish limits, freeze and runtime stop behavior.

## Verification

Run the focused source checks in an existing project venv. The explicit Chromium probe starts a fixture server on loopback port `48931`. Use unused port `48931`, temporary data and an environment without provider keys. The probe writes screenshots and JSON under the supplied private output directory.

```sh
python -m pytest -q tests/test_dashboard_header.py
probe_dir=$(mktemp -d)
TOLLGATE_HOME="$probe_dir/data" python tests/dashboard_header_browser_probe.py "$probe_dir/evidence" "$chromium_path"
```

The [browser probe](../tests/dashboard_header_browser_probe.py) covers DE/EN, standalone header geometry, embedded toolbar layout and keyboard reachability. The [committed browser evidence](evidence/bp-design-01-20261110/browser/browser-checks.json) is historical. With fixture data, verify wide and compact layouts, valid/invalid hashes, keyboard provider detail, limit-editor focus and escape/close, and loading, empty, error and disabled states. Record the tested source and size. Native claims need an isolated candidate and real WKWebView evidence at the matched logical sizes. [Native requirements](../native/macos/README.md)

## Magnet mode (shared family window frame)

Work plan `7bb627e45ec3`, design `d08b73529010`. `native/macos/FamilyWindowMagnet.swift` is the
KiraBridge implementation (protocol in KiraBridge `docs/UI-SCHEMA.md`): shared outer frame in
`…/KiraBridge Family/Window Magnet/state.json` (v1, AppKit points, origin lower left), flock on
`state.lock`, atomic replace; join at start with the window's own frame (adopt the shared frame
when family peers run), publish moves while foreground, follow foreign changes; minimum 820×640.
The green toggle (top-right) exists only inside the native host: the WKWebView message handler
`magnet` accepts exactly `{action:"toggle"}` from the verified dashboard origin, the host pushes
the state back (`window.__tgMagnet`). Default on. The Swift fixture test covers the protocol; the
on-screen window behaviour is accepted by the owner.

## Workspace side columns and Showbox tabs

Work plan `7bb627e45ec3`, design `d08b73529010` (#811). The workspace has two side columns of one
fixed width of 292 each; the drag handles, their keyboard and double-click logic and the stored
widths are gone (the title-bar switches stay). Each side carries an optional segmented tab row
directly under the header: its regular content (Providers / Details) and **Showbox**. The player
is the pinned `static/np/showbox.mjs` + `showbox.css`, a byte copy of ThreadDesk's module
(SHA-256 of `showbox.mjs` is asserted in `tests/test_workspace_ui.py`); `tollgate-showbox.js`
mounts it per side (`app` = `tollgate`, `seite` = `links`/`rechts`) only while the tab is selected
and its column is visible, and destroys it otherwise, so nothing is requested before a Showbox tab
is opened. **Settings → Showbox tab left/right** hide a row per side (stored per side, as is the
selected tab). The feed is `TOLLGATE_SHOWBOX_BASE_URL` (default: the same public Showbox server as
ThreadDesk); an empty value switches the tabs off. The embedded variant never shows them.

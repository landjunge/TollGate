# TollGate UI schema

This is the implementation contract for the TollGate dashboard in a browser and in the macOS development host. [Workflow control](WORKFLOW-CONTROL.md) defines which budget and stop actions the product can enforce.

## Current shell and routes

| Area | Owner and behavior |
| --- | --- |
| Native window | AppKit starts on the usable display area. The centered green magnet is enabled by default and shares the outer window frame with participating Family apps. The foreground window publishes the frame on re-enable. The app opens `/workspace` on its confirmed local backend and the six product icons bring each app forward. Close hides the window. [AppKit host](../native/macos/main.swift) · [Native lifecycle](../native/macos/README.md) |
| Native startup | If another native TollGate backend holds the selected data directory, the new window shows a localised startup message and keeps its owned dashboard origin unset. The running backend retains its data, port and session. [Native lifecycle](../native/macos/README.md) |
| Browser entry | FastAPI serves `/dashboard` as the control plane and `/workspace` as the costs and providers workspace. Language accepts `?lang=` then a cookie then browser preference. Copy mode accepts `?mode=` then a cookie, with plain wording as the default. [Dashboard endpoint](../src/tollgate/server_v1.py#L666) |
| Embedded entry | A host with its own origin-bound WebView may load `/dashboard?embed=1` as its main document. The host supplies one family header. TollGate groups its five destinations, status and More tools in a single workspace toolbar. At ≤720 px, the destinations remain on one independently scrollable row, with status and More tools below. Language and wording links carry the opt-in forward. [Dashboard template](../src/tollgate/dashboard_html.py) |
| Web frame | The DOM owns a 100 px sticky header with the original wordmark, six centered 44 × 44 px family targets, and a 44 × 44 px More tools disclosure. Below it, a horizontal navigation row leads to an independently rendered main view with a `1040px` CSS maximum width. The header compacts at ≤760 px, and navigation scrolls horizontally at ≤720 px. [Dashboard template](../src/tollgate/dashboard_html.py) · [Family app bar](../src/tollgate/static/np/networkpunkt-appbar.css) |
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
host opens `/workspace` after confirming the owned backend. The Dashboard link remains available from the workspace. [Native lifecycle](../native/macos/README.md)

## Agent Authority alignment

The [Agent Authority reference](https://github.com/landjunge/AgentAuthority/blob/0b27b01df5a6f0da19e5ad4424449a8134b26aac/docs/native-macos-20261012/native-dark.png) and [its native controls](https://github.com/landjunge/AgentAuthority/blob/0b27b01df5a6f0da19e5ad4424449a8134b26aac/native/macos/Sources/AgentAuthorityMac/Theme.swift) set the family target. ThreadDesk decisions are Big Plan `cd7aae5362cd`, `eb87628ca009` and TollGate Arbeiten `0c094afbe3dc`, `3c200d6c4c69`.

| Target | Current gap |
| --- | --- |
| A 100 px header and 240 px default navigation and detail widths let the three panes align with the Family shell. | The native window opens the three-pane workspace. At 900 px and below, the sidebars open as overlays with the same width when space permits. The Dashboard link opens the full control plane. |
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

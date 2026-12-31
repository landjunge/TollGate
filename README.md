<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.de.md">Deutsch</a></p>

<p align="center">
  <img src="assets/readme/normalized/TollGate-large.svg" alt="TollGate" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge#readme" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk#readme" title="ThreadDesk"><img src="assets/readme/normalized/ThreadDesk-small.svg" alt="ThreadDesk" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass#readme" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority#readme" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign#readme" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/KirOS#readme" title="KirOS"><img src="assets/readme/normalized/KirOS-small.svg" alt="KirOS" width="48" height="48"></a>
</p>

<!-- README-MEDIA:START -->
## Screenshots

_Updated screenshots of the current native macOS interface will follow._

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/TollGate-dark.svg"><img src="assets/design/wordmarks/TollGate-light.svg" alt="TollGate" width="280"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg" title="macOS Apple Silicon PKG 1.0.12.1230.3 preview-1.0.12-bb1d7839"><img src="assets/readme/download-macos-apple-silicon.svg" alt="Download macOS Apple Silicon PKG 1.0.12.1230.3" width="190" height="52"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg" title="macOS Intel PKG 1.0.12.1230.2 preview-1.0.12-bb1d7839"><img src="assets/readme/download-macos-intel.svg" alt="Download macOS Intel PKG 1.0.12.1230.2" width="190" height="52"></a>
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-f577f173/TollGate-1.0.12-f577f173-debian-server-amd64.deb" title="Debian Server preview-1.0.12-f577f173"><img src="assets/readme/download-debian-server.svg" alt="Download Debian Server" width="190" height="52"></a>
</p>
<p align="center"><a href="https://github.com/landjunge/TollGate/archive/refs/heads/main.zip">Quellcode herunterladen / Download source ZIP</a></p>
<!-- AUTO-DOWNLOADS:END -->

<p align="center"><strong>A safety gate for AI agents.</strong></p>

<!-- family-discovery-v1 -->
## Start here

**Set limits for what your AI can call and spend.**

Think of TollGate as a spending limit and a checkpoint in front of connected AI services. For example, if an agent keeps asking the same tool for help, TollGate can stop repeated calls that pass through it. It can also explain why a call was allowed or blocked. Calls made directly to a provider outside TollGate are not covered.

In the Family, [4AllPass](https://github.com/landjunge/4AllPass) handles credentials and TollGate handles call limits and model routing. Preview packages for macOS and Debian are listed under [Downloads](#downloads). From source, you can also run a demo without provider keys. The coordinated workflow across the Family is still in development.

[KiraBridge Family overview](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

**Contribute:** [See open tasks and report issues](https://github.com/landjunge/TollGate/issues).

**Good first issues:** [Try the demo without credentials](https://github.com/landjunge/TollGate/issues/98) · [Clarify the source download](https://github.com/landjunge/TollGate/issues/99).

## What TollGate does

TollGate checks model and tool calls routed through its configured gateway. It can stop repeated calls, apply usage limits and show why a call was allowed or blocked. This is useful when an agent keeps retrying the same tool. Provider invoices and unrelated terminal processes are outside that control.

## Features and status

The macOS source includes a dashboard (⌥0) with daily spend, calls, protected agents, errors and budget usage. Click a metric to open its related view. The nine existing views retain their shortcuts (⌥1 through ⌥9) and group related data into cards.

In development source, the Showboxes add Films (a random demo every minute: general ones and the app's own), Help, News and Extras next to campaigns.

Workflow reservations can bind an OpenRouter account reference. Only an eligible, proven unsent denial can receive a deterministic successor. A catalog service alone cannot authorize paid requests.

| Status | Scope |
| --- | --- |
| Available from source | **Protect** limits and freezes new calls, **Route** uses configured provider health and failover, and **Prove** simulates outages and recovery. The local dashboard, OpenAI-compatible gateway, MCP and n8n are documented. TollGate MCP also exposes a bounded, read-only page of its versioned K03 model-capability catalogue, with a catalog-only mode that skips provider-key loading. |
| Experimental | The workflow guard records reservations, stops and usage for connected adapters. Its synthetic demo runs without provider keys. A provider tariff database with a server, daily updates, offline sync, cost and budget accounting and a cost workspace (`/workspace`) is in development and runs only when configured. The macOS AppKit host and Family embedding are development work. |
| Planned | A live, coordinated workflow with KiraBridge and 4AllPass, plus verified usage visibility for additional provider plans. |

Connected paid workflows share a [project budget](docs/WORKFLOW-CONTROL.md#project-budget). An unconfirmed dispatch blocks further paid sends in that project until final evidence arrives. Approval follows the signed-in user across devices.

In the current source, a client's daily dollar limit also counts the estimated cost of the request being checked. Previously, a request could still pass just below the limit. The estimate is rough, and parallel requests are not reserved in dollars, so actual spending can still exceed the limit. The preview packages below do not include this change. [Cost limits](docs/COST_LIMITS.md)

## Downloads

The [1.0.12 preview for commit `bb1d7839`](https://github.com/landjunge/TollGate/releases/tag/preview-1.0.12-bb1d7839) includes the following verified packages.

- [Apple Silicon · PKG 1.0.12.1230.3](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.sha256) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.manifest.json)
- [Intel Mac, macOS 13 or later · PKG 1.0.12.1230.2](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg.sha256) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/intel-1230.2-manifest.json)
- [Debian 13 server for amd64](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-bb1d7839-debian-server-amd64.deb) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/debian-SHA256SUMS) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/debian-manifest.json)

**Intel build 1230.2 fixes the FastAPI startup error.** If you installed build 1230.1, quit TollGate and run the new installer. The updated app started successfully as a regular user with a separate test profile.

**Apple Silicon build 1230.3.** GitHub checks covered package permissions and the backend self-test using the bundled Python as a regular user. Installation and a desktop launch on Apple Silicon remain untested.

Both PKGs are unsigned. The apps have ad hoc signatures without an Apple Developer ID or notarization. Back up the app and profile separately before replacing an existing installation. Download the PKG and its checksum to the same folder. Run the command for your Mac in that folder. Open the PKG in macOS Installer only after an `OK` result. It installs to `/Applications/TollGate.app`. Stop if macOS blocks installation and keep system protections enabled.

- **Apple Silicon** · `shasum -a 256 -c TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.sha256`
- **Intel** · `shasum -a 256 -c TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg.sha256`

## Installation

The desktop launchers share one profile resolver. Set `TOLLGATE_HOME` to the directory containing `User` if both the old and Family profiles hold data. The provider server requires a separate absolute data directory. See the [profile and offline release checks](docs/TOLLGATE-PROFILE-RELEASE.md).

The dashboard distinguishes an unavailable daily usage report from a measured zero. Catalog copies preserve hourly and per-count pricing during synchronization.

With Python 3.11+ and permission under the [license](LICENSE), run the local Protect demo from the source checkout:

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
./scripts/ten-minute.sh
```

The demo exercises a blocked tool loop and shows the result in the local dashboard at `http://127.0.0.1:8787/dashboard`. Real provider calls require configured provider accounts. [Quick start](docs/QUICKSTART.md)

The local accounting adapter reports policy thresholds without recording alerts. Policy changes and worker reservations remain separate.

## Documentation

[User guide](docs/USER_GUIDE.md) · [Workflow control](docs/WORKFLOW-CONTROL.md) · [Provider data and costs](docs/server/README.md) · [MCP](docs/MCP.md) · [macOS development host](native/macos/README.md) · [Technical and historical reference](docs/README-REFERENCE-20261130.md) · [Website](https://tollgate.netzwerkpunkt.de/)

## License

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license from the rightsholder. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license and has not undergone legal review. Previously granted MIT rights for historical TollGate versions remain intact. Existing downloads and older releases may retain their original terms; this change does not retroactively relicense them.

Product concept and architecture: **Daniel Filipek (landjunge)**. AI assists with implementation and documentation. The documented checks do not replace an independent security audit; verifiable reviews are welcome.

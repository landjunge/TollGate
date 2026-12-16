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

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/TollGate-dark.svg"><img src="assets/design/wordmarks/TollGate-light.svg" alt="TollGate" width="280"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <img src="assets/readme/download-macos-apple-silicon.svg" alt="macOS Apple Silicon: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-macos-intel.svg" alt="macOS Intel: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-debian-server.svg" alt="Debian Server: In Vorbereitung / Coming soon" width="190" height="52">
</p>
<p align="center"><a href="https://github.com/landjunge/TollGate/archive/refs/heads/main.zip">Quellcode herunterladen / Download source ZIP</a></p>
<!-- AUTO-DOWNLOADS:END -->

<p align="center"><strong>A safety gate for AI agents.</strong></p>

<!-- family-discovery-v1 -->
## Start here

**Set limits for what your AI can call and spend.**

Think of TollGate as a spending limit and a checkpoint in front of connected AI services. For example, if an agent keeps asking the same tool for help, TollGate can stop repeated calls that pass through it. It can also explain why a call was allowed or blocked. Calls made directly to a provider outside TollGate are not covered.

In the Family, [4AllPass](https://github.com/landjunge/4AllPass) handles credentials and TollGate handles call limits and model routing. You can try TollGate from source, including a demo without provider keys. The coordinated workflow across the Family is still in development.

[KiraBridge Family overview](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

**Contribute:** [See open tasks and report issues](https://github.com/landjunge/TollGate/issues).

**Good first issues:** [Try the demo without credentials](https://github.com/landjunge/TollGate/issues/98) · [Clarify the source download](https://github.com/landjunge/TollGate/issues/99).

## What TollGate does

TollGate checks model and tool calls routed through its configured gateway. It can stop repeated calls, apply usage limits and show why a call was allowed or blocked. This is useful when an agent keeps retrying the same tool. Provider invoices and unrelated terminal processes are outside that control.

## Features and status

| Status | Scope |
| --- | --- |
| Available from source | **Protect** limits and freezes new calls, **Route** uses configured provider health and failover, and **Prove** simulates outages and recovery. The local dashboard, OpenAI-compatible gateway, MCP and n8n are documented. TollGate MCP also exposes a bounded, read-only page of its versioned K03 model-capability catalogue, with a catalog-only mode that skips provider-key loading. |
| Experimental | The workflow guard records reservations, stops and usage for connected adapters. Its synthetic demo runs without provider keys. A provider tariff database with a server, daily updates, offline sync, cost and budget accounting and a cost workspace (`/workspace`) is in development and runs only when configured. The macOS AppKit host and Family embedding are development work. |
| Planned | A live, coordinated workflow with KiraBridge and 4AllPass, plus verified usage visibility for additional provider plans. |

### KiraBridge work reference

A [K07 usage report](docs/contracts/kiros-tollgate-v1.md) can include an optional `work_id` (`tw-` followed by 32 lowercase hexadecimal digits). TollGate stores this reference separately when it first records the receipt. Keep the same `evidence_ref` when retrying a report after a lost response. A conflicting reference returns `duplicate: true` and `work_id_status: conflict`. A receipt originally recorded without a work ID stays unbound. The reference grants no permissions and has no effect on prices or billing.

The local Python recorder accepts an optional `work_id` keyword on `record_usage`. The usage audit entry retains a valid reference. Free-form metadata cannot set it. It grants no permissions and does not deduplicate calls or change counters.

### Model catalogue and macOS dashboard

In [catalogue mode](docs/MCP.md#central-model-catalogue), `--catalog-only` exposes just the read-only `keys_kiros_capabilities` query. The [Groq dataset](docs/research/providers/groq.json) covers four models. It includes published rates for GPT-OSS 120B and 20B. Enterprise rates for both Llama models remain unknown. TollGate does not count them as zero cost.

In the native macOS dashboard, the magnet toggle sits in the header alongside “More tools”.

**Checking a charge in the development version.** Use `work_id` to find the related assignment and `evidence_ref` to identify a specific usage report. Two separate calls for the same assignment can have different costs. Compare their receipts before adding the amounts.

## Downloads

The source version is **1.0.12**. The [announcement release](https://github.com/landjunge/TollGate/releases/tag/announce-public) has no installer assets. The source ZIP above is the starting point for a local setup.

The [manual Intel workflow](.github/workflows/intel-candidate.yml) runs only on initial creation of `build/intel-<sha>` at the reviewed commit (40 lowercase hex digits). Keep this branch reserved permanently. Only the first attempt can build. The workflow produces an ad hoc signed macOS 13+ ZIP, verification report and SHA-256 checksums as a workflow artifact. It publishes no release. The app expects an existing `~/tollgate/.venv/bin/python` in the current user's home and runs `--check` before starting the backend. [Runtime and verification](native/macos/README.md#intel-candidate)

## Installation

With Python 3.11+ and permission under the [license](LICENSE), run the local Protect demo from the source checkout:

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
./scripts/ten-minute.sh
```

The demo exercises a blocked tool loop and shows the result in the local dashboard at `http://127.0.0.1:8787/dashboard`. Real provider calls require configured provider accounts. [Quick start](docs/QUICKSTART.md)

## Documentation

[User guide](docs/USER_GUIDE.md) · [Workflow control](docs/WORKFLOW-CONTROL.md) · [Provider data and costs](docs/server/README.md) · [MCP](docs/MCP.md) · [macOS development host](native/macos/README.md) · [Technical and historical reference](docs/README-REFERENCE-20261130.md) · [Website](https://tollgate.netzwerkpunkt.de/)

## License

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license from the rightsholder. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license and has not undergone legal review. Previously granted MIT rights for historical TollGate versions remain intact. Existing downloads and older releases may retain their original terms; this change does not retroactively relicense them.

Product concept and architecture: **Daniel Filipek (landjunge)**. AI assists with implementation and documentation. The documented checks do not replace an independent security audit; verifiable reviews are welcome.

A trusted local adapter can explicitly reserve one successor after TollGate confirms a budget or admission denial before dispatch. The successor stays bound to the exact original request, account and quote. TollGate checks admission and reserves funds again. A dispatched or ambiguous attempt cannot be continued through this API.

Use `tollgate workflow-budget PROJECT WORKFLOW ACTOR` to read one worker’s remaining workflow budget. Add `--consumer CONSUMER --limit-usd 10` to set the existing workflow’s worker limit to USD 10. The amount is an absolute limit and preserves recorded spending. Add `--authorize-increase` only when explicitly raising an existing limit.

The stored OpenRouter credit view for KirOS checks the selected account's credential reference against the latest snapshot. It includes the snapshot time and reports unavailable if provenance is missing or the account binding changed. This view makes no provider request.

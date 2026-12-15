# Tollgate — MCP

**Product:** [landjunge/TollGate](https://github.com/landjunge/TollGate)  
**Package entry:** `python -m tollgate` (or `tollgate mcp`)

No `gnom_hub.keys` module. Gnom is only a **client**.

---

## 1) Stdio MCP (Cursor / Claude Desktop / agents)

```bash
# After: pip install -e .  (or git+https://github.com/landjunge/TollGate.git)
# Desk:   unset → ~/.tollgate
# USB:    auto if repo under /Volumes|/media|/mnt, or:
export TOLLGATE_PORTABLE=1
# Explicit data root (best on multi-host stick):
# export TOLLGATE_HOME=/path/to/WS-tollgate

python -m tollgate
# same: tollgate mcp

# Optional model-catalog-only client (read-only; does not load provider keys):
TOLLGATE_HOME=/path/to/WS-tollgate python -m tollgate --catalog-only
# same through the installed CLI:
tollgate mcp --catalog-only
```

The stdio transport writes standard newline-delimited JSON-RPC messages. The
reader also accepts the historical `Content-Length` input framing for existing
local callers.

### Cursor `mcp.json` (no machine-local absolute paths)

```json
{
  "mcpServers": {
    "tollgate": {
      "command": "python",
      "args": ["-m", "tollgate"],
      "env": {
        "TOLLGATE_PORTABLE": "1"
      }
    }
  }
}
```

USB details: [PORTABLE.md](PORTABLE.md).

Repo example: [`configs/mcp-tollgate.example.json`](../configs/mcp-tollgate.example.json).

The local stdio server returns one JSON-RPC response per line for newline-delimited
clients. Clients using `Content-Length` framing receive framed responses. The
`tools/list` and `resources/list` results contain arrays of tool and resource
entries. A client must launch the configured process on the host running TollGate.

Der lokale stdio-Server antwortet bei zeilenbasierten Clients mit einer JSON-RPC-
Antwort pro Zeile. Clients mit `Content-Length` erhalten Antworten im gleichen
Format. `tools/list` und `resources/list` liefern Listen mit Werkzeugen und
Ressourcen. Der Client muss den konfigurierten Prozess auf dem TollGate-Rechner
starten.

### Tools (stdio) — names match `src/tollgate/mcp_tools.py`

| Tool | Zweck |
|------|--------|
| `keys_dashboard` | Grades, usage, smart route |
| `keys_control` | Health, burn, resilience, attention (Protect·Route·Prove) |
| `keys_desk_status` | Compact status (freeze · score · spend) |
| `keys_resilience` | AI Resilience Score 0–100 + policy |
| `keys_chaos_status` | Chaos injects + last DR report |
| `keys_agent_protect_check` | Dry-run max_tool_calls / budgets for a consumer |
| `keys_audit` | Query deny/usage audit trail (who/why) or summary |
| `keys_report` | Daily Protect·Route·Prove operator brief (json/md) |
| `keys_alert_test` | Webhook probe or event catalog |
| `keys_diagnose` | Issues + actions |
| `keys_status` | Inventory / one provider |
| `keys_kiros_capabilities` | Read-only, paged projection of the existing `tollgate.kiros.v1` K03 model catalogue |
| `keys_route` | Intent → provider + fallbacks |
| `keys_preflight` | Spend-gate before a call |
| `keys_usage` | Today’s token/call ledger |
| `keys_config_get` / `keys_config_patch` | Read / deep-merge `keys_app.json` |
| `keys_limits` | Remaining budget for a provider |
| `keys_auto_update` | start / stop / once |
| `keys_call` | Generic provider op |
| `keys_web_search` | Brave via admission |
| `keys_elevenlabs_budget` | TTS floor (`ELEVENLABS_MIN_REMAINING`) |
| `keys_zen_chat` | OpenCode Zen free chat |
| `keys_research` | Offline distill research |

`keys_freeze` reads the admission state with `status`, freezes it with `on`,
and opens it with `off`. An invalid action is rejected before changing the state.
The local stdio operator can read accounting policies and spend with
`keys_accounting_budget_status` and save a policy with
`keys_accounting_budget_set_policy`. Limits are integer USD microdollars.
A policy in `hard` mode returns a stop decision to the accounting budget check.
These tools are available to the local stdio connection. Other transports keep
their existing authorization and catalogues.

`keys_freeze` liest mit `status` den Sperrzustand, sperrt mit `on` und öffnet
mit `off`. Ungültige Aktionen werden vor einer Änderung abgewiesen. Über die
lokale stdio-Verbindung lassen sich Budgetregeln und Ausgaben mit
`keys_accounting_budget_status` lesen und Regeln mit
`keys_accounting_budget_set_policy` speichern. Limits werden als ganze
US-Mikrodollar angegeben. Im Modus `hard` liefert die Budgetprüfung eine
Stoppentscheidung. Andere Transporte behalten ihre Berechtigungen und Kataloge.

### Resources

| URI | Inhalt |
|-----|--------|
| `keys://app/config` | `keys_app.json` |
| `keys://app/usage` | `keys_usage.json` |
| `keys://app/dashboard` | Dashboard snapshot |
| `keys://app/research` | Research notes |

### Central model catalogue

`keys_kiros_capabilities` exposes the existing TollGate K03 capability query and
current K01 price rows over the same local provider database used by
`/v1/kiros/capabilities`. It accepts
optional `need` (capability names), `provider`, and `min_context` filters, plus
an exact `model_ids` candidate set (up to 20) and `offset`/`limit` pagination
(`limit` 1–20). The response keeps published
capability matches separate from models whose capabilities are unknown and
includes the provider-database epoch/revision and sync freshness fields so
clients can invalidate a local cache. It is read-only and advisory: it does not
choose, launch, authorize, or budget a model, and it does not claim live CLI
availability. The owning client checks its own executable, permissions and
runtime before offering a model.

This MCP tool is a transport projection of the existing K03 domain function,
not a second model database. Resource/usage details remain available through the
existing K02/K04 interfaces; MCP exposure for those operations and
the family MCP/ACP, tool, skill and workflow registries is not implied here.
Use `--catalog-only` for clients that need this read surface but must not receive
the ordinary keys dashboard, configuration, provider-call or webhook tools; the
process skips key-file import and lists only `keys_kiros_capabilities`.

---

## 2) HTTP surface (Tollgate server, **:8787**)

Run:

```bash
tollgate serve
# → http://127.0.0.1:8787/docs
```

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/v1/health` | Liveness + circuits |
| `GET` | `/v1/providers` | Inventory grades (masked keys) |
| `GET` | `/v1/budget` | Remaining limits |
| `POST` | `/v1/route` | intent → provider/model |
| `POST` | `/v1/invoke` | admit + call + meter |
| `GET` | `/v1/usage` | Daily ledger |
| `GET` / `POST` | `/v1/config` | Read / deep-merge config (**desk-local; not for public bind**) |

Header: `X-Consumer-Key: n8n` (placeholder until hashed consumer secrets).

```bash
curl -s http://127.0.0.1:8787/v1/health | jq .
curl -s -X POST http://127.0.0.1:8787/v1/route \
  -H 'Content-Type: application/json' \
  -H 'X-Consumer-Key: cursor' \
  -d '{"intent":"free_llm"}'
```

> **Not** Gnom hub `:8080` `/api/mcp/keys/*`. That was the old in-hub surface. Prefer this product’s `/v1/*` or stdio MCP.

---

## 3) Gnom as client (optional)

Gnom may still expose hub tools that **delegate** into Tollgate after `pip install tollgate`.  
That is integration, not ownership — implement against `from tollgate import …`, not a forked keys tree.

---

## Metering through MCP

`keys_zen_chat`, `keys_web_search`, and `keys_call` go through `KeysService.call` / gateway →  
**limits + usage + circuit feedback** on the response.

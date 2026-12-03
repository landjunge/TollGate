# B02 – Vorhandene Provider-Anbindungen (origin/main a98b2ea, Stand 2026-12-03)

## Anbindungswege im Code
1. **Key-Provider-Module** (`deepseek`, `openrouter`, `opencode_zen`, `nvidia`, `minimax`, `google`, `brave`, `elevenlabs`; `worker` = DeepSeek mit anderem Key): je `api_key()`, `status(live=)` und anbieterspezifische Ops. Registry `provider_ops/registry.py` (`STATUS`, `OPS` als Dict-Lambdas).
2. **Abo-Plan-Snapshots** (`provider_ops/plan_status.py`, Schema `tollgate-plan-snapshot-v1`) für **codex** (CLI-RPC `app-server account/rateLimits/read`, Session-Logs), **claude** (Statusline, `~/.claude.json` cachedUsageUtilization, Limit-Meldungen in Logs), **grok** (`~/.grok/logs/unified.jsonl`). Nur lesend, Fenster/Reset als `windows[]`.
3. **Kompatibilitätsschichten** `openai_compat` und `anthropic_compat` über `server_v1` (Fremdclients), Routing in `router.py` (feste Basis-URLs für 8 Provider).
4. **Kosten**: `cost.estimate_usd` liest `distill/<id>.json` → `usd_estimate_per_1m_tokens` (ein Input-/Output-Paar), sonst `_FALLBACK_RATES`, sonst Default 0,25/0,75 USD.
5. **Onboarding**: `provider_scaffold.py` erzeugt ein Start-Distill; `distill/README`: Destillate sind Single Source of Truth, Code liest sie.

## Matrix: Recherche (13) × Code
| Provider | Status-Op | Verbrauch/Guthaben im Code | Chat/Ops | Preisdaten | Lücke ggü. Recherche |
|---|---|---|---|---|---|
| deepseek | ja | nein | chat, models | distill (1 Paar) | Cache-/Off-Peak-Preise, Guthaben-API |
| worker | ja | nein | chat, models | wie deepseek | – |
| openrouter | ja | `credits` | chat, models | distill | /key-Limit, usage-in-response nicht genutzt |
| opencode_zen | ja | nein | chat, models | distill | Go-Pläne, /models-Preise |
| nvidia | ja | nein | models | distill | keine Preisquelle offiziell |
| minimax | ja | `probe` | – | distill | `token_plan/remains` nicht genutzt |
| google | ja | nein | – | distill, high-risk | Gemini-CLI/Antigravity, Modelle/Preise |
| brave | ja | `quota` (Header) | search | distill | – |
| elevenlabs | ja | `subscription`, `budget`, `ensure_budget` (Zeichen) | – | distill | Credits↔USD |
| telegram | ja | – | – | – | kein Kostenträger |
| codex | Plan-Snapshot | CLI-RPC + Log | – | – | keine API-Preise, kein openai_api |
| claude | Plan-Snapshot | Cache/Statusline/Log | – | – | keine Anthropic-API |
| grok | Plan-Snapshot | Log | – | – | keine xAI-API |
| openai_api | **fehlt** | – | – | – | komplett neu |
| qwen | **fehlt** | – | – | – | komplett neu |

## Befunde
1. Alle 8 Key-Provider und 3 Abo-CLIs der Recherche sind angebunden; **neu zu bauen**: openai_api, qwen; Anthropic-/xAI-**API** (nur Abo-Snapshots vorhanden).
2. Verbrauchsquellen sind heterogen und nur teils genutzt: OpenRouter `/credits` ja, `/key` und `usage` je Antwort nein; MiniMax `remains` nein; Brave nur Header-Quota.
3. Preise: nur ein Input/Output-Paar je Provider; keine Komponenten (Cache, Reasoning, Bild, Voice, Websuche), keine Quellen, keine Gültigkeitsdaten → Recherchedatensatz (Schema v1) ist strikt reichhaltiger.
4. Provider-Registrierung braucht Änderungen an Registry, `router._base_for`, `catalog`, `distill`, evtl. `plan_status` – das `ProviderAdapter`-Protocol ist ungenutzt.
5. Qwen/Gemini/OpenAI tauchen nur als Namen in Config (`high_risk_providers`) oder Compat-Schicht auf.

Quellen: `provider_ops/registry.py`, `plan_status.py`, `router.py`, `cost.py`, `distill/`, `provider_scaffold.py` @ a98b2ea; `docs/research/provider-dataset-v1.json`. Nächste: B03.

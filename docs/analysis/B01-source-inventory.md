# B01 – Quellcodeinventur TollGate (origin/main a98b2ea, Stand 2026-12-03)

Methode: AST-Analyse der Imports, Zeilenzahlen, Docstrings; Testlauf in sauberem venv (Python 3.12).

## Eckdaten
- `src/tollgate`: ca. 26 000 Zeilen Python, 82 Module/Pakete, Version 1.0.12, Python ≥ 3.11.
- Externe Abhängigkeiten nur **fastapi, uvicorn, pydantic** (Dev: pytest, httpx). Alles andere Standardbibliothek.
- Tests: 63 Dateien, **539 bestanden, 0 Fehler** (48 s) – Ausgangsbasis für alle Änderungen.
- Einstieg: Konsolenskript `tollgate = tollgate.cli:main`; HTTP `server_v1`; MCP `mcp.py`/`mcp_tools.py`; `n8n-nodes-tollgate`, `native/macos`.

## Module nach Aufgabe
| Bereich | Module (Zeilen) |
|---|---|
| Kern/Fassade | `service` 797 (KeysService), `app_config` 404, `paths`, `secrets` 159 (Key.txt/Env), `base`, `catalog` 158 (Key-Familien), `schema` 168 (Health-Schema) |
| Provider | je Anbieter ein freies Modul: `deepseek`, `openrouter` 238, `opencode_zen` 206, `nvidia`, `minimax`, `google`, `brave`, `elevenlabs`; `providers` (Re-Exports); `provider_ops/registry` (Dict-Lambdas), `provider_ops/plan_status` 540 (Abo-Plan-Snapshots), `provider_ops/adapter` 25 (Protocol `ProviderAdapter`, nirgends implementiert/verwendet) |
| Kosten/Verbrauch | `usage_ledger` 449 (Tages-Buckets Token/Calls/Zeichen), `cost` 210 (USD-Schätzung, High-Risk-Guards), `limits` 651 (Limits je Provider/Consumer), `metrics`, `report` 255 |
| Budget/Admission | `gateway/` (`admit` L4 fail-closed, `circuit` 472, `decision`, `context`, `entry`), `policy` 196, `protect/` (free_policy, freeze, rates, package_deny), `agent_gate` 232, `workflow_guard/control/observations` |
| Routing | `router` 391, `route/decision`, `failover`, `resilience`, `soft_fail` (Fan-in 26), `prove/availability` |
| Schnittstellen | `server_v1` 1296 (HTTP /v1, Consumer), `openai_compat` 514, `anthropic_compat` 386, `chat_stream`, `chat_route`, `mcp`, `mcp_tools` 739, `agent_events`, `authority_emit`, `client` |
| Identität | `consumers` 446 (Multi-Consumer), `identity/` |
| Betrieb | `cli` 1082, `doctor` 614, `snapshot` 310, `auto_update` 149 (Hintergrund-Update Status/Modell-Caches), `audit_log`, `certificate`, `chaos` 604, `dashboard_html` 1539, `i18n` 1354, `help_text` |
| Forschung | `research_notes` (Fassade), `distill/` (12 kleine JSON je Provider + loader/schema, ~2–3 KB) |
| Platzhalter | `accounting/`, `audit/`, `identity/` nur `__init__` (36–52 Zeilen) |

## Abhängigkeiten (Fan-in)
Zentrale Querschnittsmodule: `soft_fail` (26 Importeure), `app_config` (24), `gateway` (21), `paths` (20), `secrets` (16), `audit_log` (14), `consumers`/`usage_ledger` (je 13), `limits` (10), `base`, `research_notes` (10). Die Provider-Module sind Blätter; Kopplung läuft über `provider_ops/registry` und `service`.

## Befunde
1. **Kein Provider-Adapter im Einsatz**: `ProviderAdapter` (Protocol, „M9 target shape“) existiert, die Registry nutzt Dict-Lambdas; neuer Provider = Eintrag in Registry + eigenes Modul (+ catalog, plan_status). Korrigiert R01 („kein Interface“): Zielform vorhanden, nicht angeschlossen.
2. **Preis-/Modelldaten fehlen als strukturierte Quelle**: `distill/*.json` (12 Dateien, wenige KB) und `cost.py` halten nur grobe Schätzungen; keine Versionierung, keine Quellen/Daten je Wert.
3. **Keine Server-/Sync-Schicht** für Anbieterdaten; `auto_update` aktualisiert nur lokale Status-/Modell-Caches.
4. Große Dateien als Wartungsrisiko: `dashboard_html` 1539, `i18n` 1354, `server_v1` 1296, `cli` 1082.
5. Leere Pakete `accounting/`, `audit/`, `identity/` sind Namensräume für Folgearbeit (Budgetreservierung gehört voraussichtlich nach `accounting`/`gateway`).
6. Abhängigkeitsarm (3 Pakete) – günstig für Server-Wiederverwendung der Kernmodule ohne Zusatzlast.

Quellen: git a98b2ea; Prüfskript-Ausgaben im Board-Eintrag B01. Nächste: B02 Provider-Anbindungen.

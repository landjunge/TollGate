# B03 – Datenbanken, Datenmodelle und lokale Speicherung (origin/main a98b2ea, Stand 2026-12-03)

## Speichertechnik
**Keine Datenbank.** Kein `sqlite3`-Import im gesamten Paket. Alles liegt als JSON/JSONL-Dateien unter `<WS>/User/` (`paths.py`): `TOLLGATE_HOME`, portable/USB (`WS-tollgate` neben dem Code) oder `~/.tollgate/User`. Schreiben über Temp-Datei + Rename (`*.json.tmp`), prozessübergreifend per `filelock.FileLock` (fcntl/msvcrt, `.lock`-Sidecar). Schlüssel nicht in diesen Dateien: `secrets.py` liest `Key.txt`/Env.

## Dateien und Modelle
| Datei | Modul | Inhalt / Modell |
|---|---|---|
| `keys_app.json` | `app_config` | Konfiguration: Provider (enabled, `max_calls_day`, Limits), `high_risk_providers`, Circuits, Consumer-Hüllen; Validierung `config_validate`, Live-PATCH validiert vorab |
| `consumers.json` | `consumers` | Consumer-ID + `secret_hash` + Scopes; korrupt → fail-closed |
| `keys_usage.json` | `usage_ledger` | Tagesbucket `{day, providers{…}, consumers{…}, totals}`; je Provider/Consumer `calls, tokens_in/out, tokens, chars, usd, errors, last_call_ts, by_op, latency_*` |
| `circuits.json` | `gateway/circuit` | Circuit-Zustand je Provider, mtime-Reload bei Mehrprozessbetrieb |
| `audit.jsonl` | `audit_log` | nur anhängen, nie umschreiben (Ledger-Manipulationsspur) |
| `chaos.json`, `agent_rates`, `freeze` | `chaos`, `protect/` | Test-/Schutzzustände |
| `agent_events/<hash>.json`, workflow-Journale | `agent_events`, `workflow_control` | Job-Journale mit eigenem Schema (`dispatch_mode` bounded/stop_only, `budgets` je Actor, `attempts`) |
| `snapshot_meta.json` + Archiv | `snapshot` | portable Export/Import der obigen Dateien (Whitelist) |
| `distill/*.json` | `distill/loader` | Provider-Spezifikation (Auth, Endpoints, Ops, Limits, eine USD-Rate) – im Paket ausgeliefert, nicht Laufzeitdaten |
| Plan-Snapshots | `provider_ops/plan_status` | `tollgate-plan-snapshot-v1` (windows[], Plan, Konfidenz) |

## Befunde
1. **Ledger = Tageszähler, keine Einzelereignisse.** Kein Reservierungs-/Buchungsmodell mit IDs; keine Preis-/Verbrauchshistorie je Aufruf (nur `audit.jsonl` als Spur, ohne Kostenfelder garantiert).
2. **Tages-Ledger-Reservierung ist nur ein Call-Zähler** (Korrektur nach B05: die eigentliche Kosten-Reservierung liegt in `workflow_control`, siehe B05): `usage_ledger.try_reserve_day_call` erhöht atomar (unter Lock) `calls` um 1 und prüft `max_calls_day` (Provider + Consumer). Es gibt **keine Reservierung von Tokens/USD, keine Abrechnung gegen Reservierung, keine Freigabe ungenutzter Reservierungen** (`release`/`refund` fehlen). Für parallele Agenten mit Kostenbudget ist das die zentrale Lücke (Plan 81).
3. **`workflow_control` besitzt ein eigenes Journal** (`User/workflow_control/<hash>.json`, Budgets je Actor in Micro-USD, Reservierung/Versand/Abrechnung/Stopp) – getrennt vom Tages-Ledger.
4. **Skalierung**: eine Tagesdatei mit Gesamt-Neuschreiben pro Aufruf unter globalem Lock; bei hoher Parallelität Konfliktpunkt (Lock-Timeout 10 s Standard).
5. **Preis-/Plan-/Anbieterdaten haben keinen Speicher** außer den kleinen Distill-Dateien; keine Historie, keine Quellen, kein Sync-Zustand. Der Recherchedatensatz (Schema v1) hätte keinen Zielort.
6. **Fail-closed konsequent**: korrupte Ledger/Consumers/Config → Ablehnung statt Weiterlauf (Stärke, beibehalten).
7. **Portabilität** (USB/Desk, Snapshot) ist ein Produktmerkmal – eine Serverdatenbank muss lokale Offline-Kopie und diese Dateiwelt unterstützen (SQLite lokal wäre kompatibel mit Portabilität; Postgres nur Server).

Quellen: `paths.py`, `usage_ledger.py`, `app_config.py`, `consumers.py`, `gateway/circuit.py`, `audit_log.py`, `filelock.py`, `snapshot.py`, `workflow_control.py` @ a98b2ea. Nächste: B04.

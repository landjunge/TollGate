# B05 – Schnittstellen zu KiraBridge, KirOS, 4AllPass und Server (Stand 2026-12-03)

Nur lesend geprüft: TollGate `a98b2ea`, KiraBridge `src/kirabridge`, 4AllPass `protected_executor`. Keine Änderung an KiraBridge/KirOS (laufende Entwicklung).

## Kernbefund: `workflow_control` ist bereits der Budgetvertrag
`tollgate.workflow_control` (Doku `docs/WORKFLOW-CONTROL.md`): ganzzahlige Micro-USD, Topf je Akteur über den gesamten Auftrag, `reserve` (atomar das Maximum der festen Quote), `dispatch` (Versandmarke mit fsync vor dem Callback), `settle` (nur mit belastbarer Abrechnung; Rest wird frei, Überschreitung = Incident + Sperre), `stop` (dauerhafte Barriere, stornierte Reservierungen), `process_start`, Modi `bounded`/`stop_only`, Zustände `RESERVED/DISPATCH_ATTEMPTED/OUTCOME_UNKNOWN/SETTLED/DENIED`, Idempotenz über Identität+Request-Hash, bis 10 000 Versuche je Auftrag. 18 + weitere Tests (Identität, Journal, Prozess-Stopp, Beobachtungen). Daneben `agent_events` (idempotente Ereignisse; `measured/observed/estimated/unknown` strikt getrennt, unknown blockiert `start_guard`).
**Aber:** Quotes kommen aus fester Adapter-Registry; ohne Treffer `UNBOUNDED_COST`. Der Nachweis ist synthetisch; kein produktiver Anbieterweg abgenommen. Unbekannte Kosten halten das Maximum ohne TTL.

## Schnittstellen
| Gegenstelle | Weg (Ist) | Zustand |
|---|---|---|
| **KiraBridge** | `kirabridge/workflow_control_adapter.py` (`WorkflowControlAdapter`: baut `AttemptIdentity`, prüft `WorkflowControl.process_start` + `registered_process_actors`), `configured_workflow.py` (findet/pinnt TollGate-Paket), Dispatcher `team_manager/dispatcher.py` sammelt `tollgate_evidence`; TollGate optional, fehlend = geschlossene Voraussetzung | gepinnte Quelle, Anbieterweg nur nativer Codex-Ping; kein Preis-/Kontingentabruf, keine Modellwahl |
| **KirOS** | nur indirekt: `kiros_api.py` (KiraBridge-Fassade: Agenten, Schlüssel, Modelle, Tools, Freigaben **und TollGate-Budgetprüfung bleiben in KiraBridge**) | TollGate kennt KirOS nicht; Modellwahl/Ressourcenlimits/Ergebnisrückmeldung (K-Aufgaben) haben keinen Vertrag |
| **4AllPass** | `protected_executor/tollgate_adapter.py` (`TollGateDispatch`: reserve+dispatch, Import fehlschlagend geschlossen, synthetische Null-Quote „4allpass-demo-quota-v1“); Schlüssel nur im geschützten Executor, TollGate braucht sie nicht | nur Demo-Quote; TollGate-seitig liest `secrets.py` weiter `Key.txt`/Env – kein 4AllPass-Hub-Zugriff |
| **Server (neu)** | keine Schnittstelle; `auto_update` nur lokale Caches | S-Aufgaben: authentifiziertes HTTPS, Delta-Sync, getrennt von Verbrauchsdaten |
| **Clients/Fremd** | `server_v1` HTTP: `/v1/health, status, control, budget, usage, route, invoke, chat/completions, messages, models, providers, config, audit, report, circuits, freeze, chaos, certificate, alerts`, `/metrics`, `/dashboard`; MCP-Tools `keys_*` (23), n8n-Nodes; Consumer-Auth (`consumers.json`) | stabil, authentifiziert pro Consumer |
| **Familien-UI** | `static/np/networkpunkt-appbar-*` (Kopfleiste kirabridge/threaddesk/4allpass/tollgate) | rein UI |

## Befunde
1. Für KirOS-Modellwahl gibt es **keine lesende Preis-/Kontingent-API**: `/v1/budget`, `/v1/usage`, `/v1/providers` liefern Ledger-Zustand, aber keine Modell×Preis×Restkontingent-Abfrage („was kostet Aufgabe X wo, was bleibt?“).
2. Quotes sind pro Adapter fest eingetragen; ein Preisprovider (Serverdaten) könnte Quotes ableiten, aber `Quote` verlangt weiterhin vertrauten Adapter – Preisdaten dürfen Quotes nur **vorschlagen**, nicht erteilen.
3. Parallele Agenten teilen sich Töpfe nur über den Auftrag/Akteur; gemeinsame Provider-/Plan-Kontingente (Abo-Fenster aus `plan_status`) sind nicht in `reserve` eingebunden (nur `agent_gate` liest sie).
4. KiraBridge↔TollGate-Kopplung ist per Pin an eine Quelle gebunden → Änderungen an `workflow_control` müssen abwärtskompatibel bleiben (Vertragstests vorhanden: `test_workflow_control_*`).
5. 4AllPass: Schlüsselhoheit bleibt dort; Tarifdatenbank/Server dürfen nie Schlüssel enthalten (G02).
6. Rückmeldung tatsächlicher Ergebnisse (Kosten pro erfolgreicher Aufgabe) hat keinen Eingang außer `agent_events` (usage/stop) – Erfolgsfeld fehlt.

Quellen: `workflow_control.py`, `docs/WORKFLOW-CONTROL.md`, `agent_events.py`, `server_v1.py`, `mcp_tools.py` (TollGate a98b2ea); `KiraBridge/src/kirabridge/{kiros_api,workflow_control_adapter,configured_workflow}.py`, `team_manager/dispatcher.py`; `4AllPass/protected_executor/tollgate_adapter.py`. Nächste: B06.

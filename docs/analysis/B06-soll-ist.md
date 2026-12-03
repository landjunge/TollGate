# B06 – Soll-Ist-Abgleich mit den Rechercheergebnissen (Stand 2026-12-03)

Soll = Datenstandard `tollgate-provider-data-v1` + Plan 71/72/81. Ist = B01–B05.

| # | Datenbereich / Fähigkeit | Soll (Recherche) | Ist (TollGate a98b2ea) | Abstand |
|---|---|---|---|---|
| 1 | Anbieter, CLIs, Auth, Agenten-ToS | 13 Anbieter, Auth-Art, Nutzungsbedingungen | 8 Key-Provider + 3 Abo-CLIs + `catalog` (Env-Namen); keine ToS-Daten | **openai_api, qwen, Anthropic-/xAI-API neu**; ToS-Feld neu |
| 2 | Modelle, Fähigkeiten, Kontext, Lebenszyklus | 140+ Modelle mit Fähigkeiten, Kontext, Abschaltung | `list_models` live je Provider (4 Provider), keine Persistenz | strukturierte Modelldaten fehlen komplett |
| 3 | Abos/Tarife | 13 Anbieter, 52 Pläne | nur Plan-Snapshot des *eigenen* Kontos (codex/claude/grok) | Tariftabelle fehlt; Snapshot ≠ Katalog |
| 4 | API-Preise inkl. Komponenten | 451 Preiszeilen, Komponenten/Einheit/Stufe/Mindestaufladung | ein Input-/Output-Paar je Provider (`distill`) + Fallback | Komponentenmodell, Quelle, Gültigkeit fehlen |
| 5 | Limits, Parallelität, Reset | 93 Limit-Zeilen, Reset-Regeln | Nutzer-Limits (`max_*`), Circuit; Plan-Fenster nur gemeldet | Provider-Limits/Reset nicht als Daten; Abo-Reset nicht in Reservierung |
| 6 | Verbrauchs-/Guthaben-Schnittstellen | je Anbieter Art, Aktualität, Verlässlichkeit | OpenRouter `/credits`, Brave-Header, ElevenLabs-Abo, MiniMax-Probe, CLI-RPC/Log | `/key`, `usage`-in-Antwort, MiniMax `remains` ungenutzt; qwen/nvidia keine Quelle |
| 7 | Quellen, Datum, Historie | Quelle+Abrufzeit+Hash+Änderungshistorie | `distilled_at` je Datei | keine Quellenkette, keine Historie, kein Hash |
| 8 | Server als Quelle, Offline-Kopie, Delta-Sync | HTTPS, versioniert, authentifiziert | nur lokale Caches (`auto_update`) | gesamte Server-/Sync-Schicht neu |
| 9 | Hausmeister (tägliche Quellenprüfung) | Quellen prüfen, validieren, Historie | nicht vorhanden | neu |
| 10 | Kostenberechnung | Komponenten, Stufen, Rabatt, Währung | `estimate_usd` grob | neu auf Preisdaten stützen |
| 11 | Budgetkontrolle parallel | atomare Reservierung, Abrechnung, Freigabe, Stop-only | **vorhanden in `workflow_control`** (Micro-USD) | Anschluss an Gateway/Ledger-Pfad, Token-/Streaming-Fälle, unbekannte Kosten ohne TTL, Plan-Kontingente |
| 12 | Messung Qualität/Kosten pro Erfolg | `operations.measured` | `agent_events` (usage_kind, stop); kein Erfolgsfeld | Erfolgs-/Wiederholungsfelder, Aggregation |
| 13 | KirOS-Modellwahl/Ressourcenlimits | Preis-Leistung, Kontingent, Rückmeldung | keine Schnittstelle (nur KiraBridge-Budgetprüfung) | neue lesende API + Rückmeldeweg |
| 14 | Schlüsselhoheit 4AllPass | keine Schlüssel in Tarif-DB/Logs | Schlüssel im Executor; TollGate liest `Key.txt` | Prüfauftrag G02, DB-Schema ohne Secrets |
| 15 | Provider-Adapter einheitlich | standardisierter Adapter, Kern unverändert | Protocol ungenutzt; Registry + `router._base_for` + `catalog` + `distill` je Provider | Adapter-Bindung, Registrierung an einer Stelle |

Zahlen der Recherche: `docs/research/provider-dataset-v1.json` (13 Anbieter, 451 Preiszeilen, 93 unbekannte Felder).

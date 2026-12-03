# B07 – Empfehlungen: erhalten, erweitern, neu entwickeln (Stand 2026-12-03)

Grundlage für A01–A08. Alles Empfehlungen, keine Umsetzung. Nach Planregel: vorhandenes wiederverwenden, kein Ausbau ohne Bedarf.

## Erhalten (unverändert)
- `workflow_control` + `agent_events` (Vertragstests, KiraBridge-Pin) – Schnittstelle abwärtskompatibel halten.
- `gateway/admit` (fail-closed), `audit_log` (append-only), `filelock`, Snapshot/Portabilität, Consumer-Auth, `server_v1`-Endpunkte, MCP-Tools, `agent_gate`, `suggest` (nur vorschlagen).
- `plan_status` (Abo-Snapshots) als Quelle für Konto-Kontingente.

## Erweitern
1. `provider_ops/adapter.ProviderAdapter` (Protocol vorhanden) um `quote()`, `usage()` und `price_source()` erweitern; Registry-Dict-Lambdas schrittweise durch Adapter ersetzen – ein Registrierungsort statt Registry+router+catalog+distill.
2. `cost.estimate_usd` auf Preisdatensatz (Komponenten, Stufe, Gültigkeit) stützen; `distill` als lokale Offline-Kopie desselben Datensatzes führen, nicht als zweite Wahrheit.
3. `usage_ledger`: Felder `usage_kind` (measured/observed/estimated/unknown), Erfolg/Wiederholung je Aufruf; Gateway-Pfad an `workflow_control`-Reservierung anbinden (USD statt Call-Zähler) bzw. Token-/Streaming-Fälle abdecken.
4. Verbrauchsquellen anschließen: OpenRouter `/key` + usage-in-response, MiniMax `token_plan/remains`, Brave/OpenAI-Header.
5. `server_v1` um lesende Endpunkte erweitern: Modell×Preis×Restkontingent (für KirOS), Plan-/Tarifkatalog.
6. `auto_update` zum Client des Servers ausbauen (Delta-Sync, Start/3×täglich/manuell), Offline-Betrieb mit letzter gültiger Kopie.

## Neu entwickeln
1. **Providerdaten-Server** (Datenbank, versionierte Delta-API, authentifiziertes HTTPS, Historie, Quellen-/Hash-Feld, getrennte Verbrauchsdaten) – keine Schlüssel.
2. **Hausmeister** (Rohabruf mit Hash, Zweitquelle, Validierung gegen Schema, Änderungshistorie, Quellenausfall behält letzte gültige Daten).
3. **Adapter** für openai_api, qwen sowie Anthropic-/xAI-API (Preis-/Verbrauchsseite; Abo-Seite besteht).
4. **Schema v1.1** (Einheiten Stunde/Zeichen, Mindestaufladung strukturiert, Konfliktfeld, Hash Pflicht).
5. **KirOS-Vertrag**: Modellwahl-API + Rückmeldung tatsächlicher Ergebnisse (Kosten pro erfolgreicher Aufgabe).

## Nicht empfohlen
- Eigene Gateway-/Proxy-Neuentwicklung (R00: LiteLLM/Helicone/OpenRouter nicht als Kern); Muster übernehmen, Enterprise-/NOASSERTION-Code nicht.
- Reservierungsvertrag neu erfinden – `workflow_control` ist vorhanden.
- Datenbank für lokale Laufzeitdaten ändern, solange JSON + Lock reicht; SQLite lokal nur für die Offline-Kopie der Providerdaten prüfen (A-Aufgabe).

## Reihenfolge-Vorschlag
Schema v1.1 → Server-Datenbank/Import (S) → Hausmeister (U) → Adapter + Preis-Lesepfad in TollGate (T) → KirOS-API (K). Unabhängig parallelisierbar: Server-Schema, Adapter openai_api/qwen, Verbrauchsquellen-Anschluss.

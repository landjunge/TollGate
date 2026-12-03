# A08 – Umsetzungsplanung (Reihenfolge, Abhängigkeiten, parallele Module)

Grundlage: A01–A07, Plan 77–81. Ziel: funktionsfähige, befüllte Serverdatenbank mit getesteter API, danach Hausmeister, TollGate-Anbindung, KirOS.

## Schritt 0 – Schema v1.1 (vor jeder Implementierung)
Das Datenmodell hat drei bekannte Lücken, die alle S/U-Aufgaben betreffen und deshalb zuerst geschlossen werden:
1. `variant` explizit im Datensatz-Schema (A04-Befund, heute aus `conditions` abgeleitet bei 22 von 451 Zeilen).
2. Weitere Einheiten (Stunde, Minute, Bild, Zeichen, Suche) und je Einheit eine Berechnungsregel (R05-Mangel 4, A06-Befund 3).
3. Quellenfeld für Rohabruf: `content_sha256`, Abrufzeit, Abrufart (`raw`/`summary`) – Seiten ohne Rohabruf zählen nicht als belegt (R05-Mangel 1).
Abnahme: `qc_providers.py` 13/13 gültig gegen v1.1, alle Prototypen grün.

## Modulzuschnitt (alle im TollGate-Repo, modular, jeweils eigenes Paket und eigene Tests)
| Modul | Inhalt | Quelle |
|---|---|---|
| `providerdb` | Schema, Store, Revisionen, `change_log` | A01 |
| `adapters` (v2) | Anbieter-Adapter, Registrierung, Quote-Vorschlag | A02 |
| `hausmeister` | Abruf, Extraktion, Validierung, Plausibilität, Übernahme, Ereignisse | A03 |
| `sync` | Server-Bundles, Client-Übernahme | A04 |
| `security` | Principals, Rollen, Audit, Token-Dateien | A05 |
| `pricing` | Preisdienst (`cost_bound`, `compare`, Quote-Vorschlag) | A06 |
| `server_app` | HTTP-API (FastAPI), Dienststart, Health, Backups, Migrationen | S04–S07 |
| `client_sync`, `localstore` | Synchronisation, lokale Kopie, Alter | T01/T02 |
| UI | Fenster/Register nach KiraBridge-Vorlage | T07 |
Bestehender Kern (`workflow_control`, `agent_events`, `gateway`) bleibt unverändert; nur additive Schnittstellen.

## Abhängigkeitsgraph
```
v1.1 ─► S02 ─┬► S03 ─► S04 ─► S05 ─► S08
             ├► S06 ─────────────────┘
             └► S07 ─────────────────┘
S02/S03 ─► U01 ─► U02 ─► U03 ─► U04 ─► U05 ─► U06 ─► U07 ─► U08
S04+S05 ─► T01 ─► T02            T03 (unabhängig, 4AllPass-Abgleich)
S03 ─► pricing ─► T05 ─► T06 ─► T08          T07 (UI, parallel ab Schema/API-Entwurf)
T05/T06 ─► K01 ─► K02 … K08
alles ─► G01…G06
```
Die vorgegebene Reihenfolge (S → U → T → K → G) bleibt die verbindliche Abnahmereihenfolge; **Arbeit** läuft innerhalb dieser Pakete parallel, wo Module unabhängig sind.

## Parallel bearbeitbar (eigene Spuren)
| Spur | Aufgaben | Voraussetzung | Konflikte |
|---|---|---|---|
| A Server-Kern | S02 → S03 → S04 → S05 | v1.1 | – |
| B Betrieb | S06, S07 | S02 | Dateipfade der DB |
| C Hausmeister | U01 (Adapter je Anbieter, **je Anbieter unabhängig**), U02–U06 | S02/S03 | berührt Registrierung (admin) |
| D Client | T01/T02 | S04/S05-Entwurf (Bundle-Format aus A04 genügt zum Start) | – |
| E Kosten | pricing, T05, T06 | S03-Daten | `workflow_control` nur lesen |
| F UI | T07 | API-Entwurf | **KiraBridge-UI-Stand abgleichen** |
| G Anbieter-Verwaltung | T03 | – | 4AllPass nur lesen |
Mehrere Claude-Teams nur für klar getrennte Spuren (z. B. Adapter je Anbieter, UI neben Server); Modell/Denkstufe nach `cli-model-router`; Sicherheit/Review mit Opus, Entwicklung/Doku mit Sonnet.

## Budgetkontrolle der parallelen Agenten (Planungsregel für die Umsetzung)
- Jeder Agent bekommt eine eigene Spur und einen eigenen Topf (`workflow_control`: Akteur + Consumer-Lane); atomare Reservierung vor jedem bezahlten Aufruf, Abrechnung nach Messung, Freigabe nicht verbrauchter Reservierungen (A06: 8-Thread-Test).
- `stop_only`-Aufträge bleiben unberührt. Keine neuen Drosselungen ohne Auftrag; Tests laufen ohne Netz und ohne bezahlte Aufrufe.
- Teamarbeit nur, wenn der erwartete Gewinn den Mehrverbrauch rechtfertigt (sparsam arbeiten); Standard bleibt Einzelarbeit.

## Lieferweise
Kleine Pull-Requests je Modul, jeder mit Tests, README-/Doku-Eintrag und Gegenprobe; nach grüner CI zusammenführen (eigene Regel: fertige Arbeit sofort mergen). Vor jedem Eingriff in KiraBridge/KirOS/4AllPass Stand abgleichen, nur additive Verträge.

## Entscheidungen und Risiken
| Thema | Entscheidung / Stand |
|---|---|
| Serverstandort | Debian-Server (netcup vServer, `ssh netcup`) – **S01 beginnt mit nur lesender Prüfung**; Änderungen am Server erst nach Freigabe des Plans und mit Rückfallweg |
| Server-Code | im TollGate-Repo als eigener Einstiegspunkt, kein neues Repo (github-hygiene) |
| Datenbank | SQLite WAL (A01); PostgreSQL-neutrales SQL hält den Umstieg offen |
| Rohabruf | erste echte Umsetzung in U01; ohne ihn bleibt T2 „nicht belegt“ |
| Lizenz LiteLLM-Preisdatei | offen (R00); nicht als Quelle nutzen, bis geklärt |
| Mindestaufladung OpenRouter | Widerspruch FAQ/AGB offen |
| Mängel aus R05 | bleiben in G06 als einzeln geführte offene Mängel, bis belegt behoben |

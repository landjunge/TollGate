# Anbieterdaten, Server, Kosten – Dokumentationsindex

Technische Dokumentation der Tarif-/Kostenfunktionen von TollGate (Entwicklungsstand; läuft nur, wenn eingerichtet).

| Thema | Dokument |
|---|---|
| Recherche, Datenstandard, Qualität | [`docs/research/`](../research/) (`provider-data-schema-v1.json`, `R05-quality-report.md`, `R07-acceptance.md`) |
| Bestandsanalyse | [`docs/analysis/`](../analysis/) (B01–B07) |
| Architektur (Datenbank, Adapter, Update, Sync, Sicherheit, Integration, QS, Umsetzung) | [`docs/architecture/`](../architecture/) (A01–A08, getestete Prototypen) |
| Server einrichten/prüfen, Datenbank, Import | [S01](S01-server-check.md) · [S02](S02-database.md) · [S03](S03-import.md) |
| Server-API, Zugriffsschutz | [S04/S05](S04-S05-api-and-security.md) |
| Sicherung, Wiederherstellung, Migration, Betrieb | [S06/S07](S06-S07-backup-and-operations.md) · [S08 Abnahme](S08-acceptance.md) |
| Hausmeister (automatische Aktualisierung) | [U01–U06](U01-U06-hausmeister.md) · [U08 Abnahme](U08-acceptance.md) |
| TollGate-Anbindung: Abgleich, lokale Kopie, Offline | [T01/T02](T01-T02-client-sync.md) |
| Konten, Verbrauch, Kosten, Budget | [T03–T06](T03-T06-accounting.md) |
| Kosten-Arbeitsbereich und Auswertungen | [T07/T08](T07-T08-workspace.md) · [T09 Abnahme](T09-acceptance.md) |
| KirOS-Vertrag | [`docs/contracts/kiros-tollgate-v1.md`](../contracts/kiros-tollgate-v1.md) · [K01–K08](K01-K08-kiros.md) |
| Gesamtabnahme | [G01–G06](G-acceptance.md) |
| Service-Vorlagen | `tollgate-server.service`, `tollgate-backup.*`, `tollgate-hausmeister.*` (hier) |

Prüfskripte: `scripts/provider_server_acceptance.py` (S08), `scripts/hausmeister_acceptance.py` (U08), `scripts/g01_live_chain.py`, `scripts/g02_security_scan.py`, `scripts/g05_live_ops.py`, `scripts/workspace_browser_probe.mjs`.

# A01 – Datenbankarchitektur Provider-Server (Entwurf, Stand 2026-12-03)

Grundlage: R06/R07 (Datensatz, Auflagen), B03/B07 (Bestand, Empfehlungen), Plan 71/72. Artefakte: `provider-db-v1.sql`, `provider_db_prototype.py` (getestet).

## Entscheidung Technologie
**SQLite (WAL) für Server *und* lokale Offline-Kopie, ein gemeinsames Schema; SQL bleibt PostgreSQL-neutral.**
Gründe: Datenmenge ≈ 0,5 MB (13 Anbieter, 451 Preise); wenige Schreiber (Hausmeister, ein Prozess), viele lesende Clients; ein Schema für Server und Client macht Delta-Sync zum Kopieren von Zeilen/Änderungen; passt zur Portabilität/Offline (B03) und zur Familienregel „keine neue Infrastruktur ohne Bedarf“. Server-Dienst bleibt der einzige Schreibzugang (kein Direktzugriff der Clients).
**Wechselkriterium zu PostgreSQL** (Migration ohne Schemaänderung): mehr als ein schreibender Server-Prozess, > ~50 MB Daten oder Mandantentrennung/Replikation nötig. Partielle Unique-Indizes, `COALESCE`-Ausdrucksindex und JSON-als-Text sind in PostgreSQL äquivalent (`jsonb` optional).

## Datenmodell (siehe SQL)
- `provider` 1:n `source`, `access`, `model`, `plan`, `price`, `limit_rule`, `usage_interface`, `operations_fact`.
- Fakttabellen tragen tippierte Spalten für Abfragen (Preis, Kontext, Fenster …) **und** den vollständigen v1-Datensatz als `data` (verlustfrei, Schema-Erweiterungen brechen nichts).
- Jede Fakt-Zeile: `status` (official/measured/derived/unknown – nie geschätzt), `source_ids`, `checked_at`, `rev_from`/`rev_to`.
- `price`: eine Zeile je Modell × Komponente × Qualitätsstufe × Einheit × Bedingung; `amount` als Dezimal-String, NULL = unbekannt (kein Float).
- Eigene Messwerte (`operations_fact` topic `measured`) bleiben getrennt von Anbieterangaben (Status `measured`).

## Änderungshistorie
- `revision` = ein atomarer Änderungsstapel (monotone `rev_id`, Akteur, Grund, Hash) – zugleich **Sync-Cursor**.
- Änderung = alte Zeile `rev_to` setzen + neue Zeile einfügen + `change_log` (insert/update/close, alt/neu, Verweis auf `source_fetch`) in **einer** Transaktion. Nichts wird überschrieben oder gelöscht (Historie erhalten, Plan 71).
- `source_fetch`: je Abruf Zeit, HTTP-Status, `content_sha256`, `prev_sha256` → Änderungserkennung durch den Hausmeister und Beweiskette für `official` (löst R05-Mangel 1; Spalte darf nur für Altzeilen NULL sein).
- Abfragen: aktuell = Views `v_price/v_model/v_plan`; Zeitreise = `rev_from <= r AND (rev_to IS NULL OR rev_to > r)`; Delta für Clients = `change_log WHERE rev_id > cursor`.

## Abgrenzung / Sicherheit
- **Keine Schlüssel, keine persönlichen Verbrauchsdaten** in dieser Datenbank (Verbrauch bleibt lokal im Ledger, getrennt synchronisiert falls gewünscht, A04). Schlüssel bleiben in 4AllPass (A05).
- Tabellen enthalten nur öffentliche Anbieterdaten → Serverdatei ohne Verschlüsselung der Inhalte ausreichend, Schutz über Transport/Authentisierung (A05), Integrität über Hashkette.

## Test (Prototyp, `python3 docs/architecture/provider_db_prototype.py`)
- Import aller 13 Datensätze: 13 Anbieter, 74 Quellen, 36 access, 135 Modelle, 58 Pläne, 451 Preise, 88 Limits, 34 Schnittstellen, 13 operations – ohne Verlust, Unique-Indizes über echte Daten erfüllt, `foreign_key_check` leer.
- Preisänderung: neue Revision 2, aktuell „999“, Zeitreise Rev 1 liefert „5.00“, Delta seit Rev 1 = 1 Änderung, seit Rev 2 = 0.

## Nachtrag (A04, 2026-12-03)
- `price.variant` ergänzt (stabiler Schlüssel für Preisvarianten, `''` = Basispreis; `conditions` bleibt freier Text). Eindeutiger Schlüssel der aktuellen Preiszeile: Anbieter × Modell × Komponente × Stufe × variant × Einheit. Grund: für 66 Schlüssel existieren mehrere offene Zeilen. Prototyp leitet `variant` bei Kollisionen aus `conditions` ab; Schema v1.1 muss ihn explizit führen.
- `source.rev_from` ergänzt (Sync-Delta). Testzahlen oben unverändert (451 Preise).

## Offene Punkte
- Schema v1.1 (Einheiten, Mindestaufladung strukturiert, Konfliktfeld) – ändert Spalten, nicht die Architektur.
- Rohinhalt der Abrufe (nur Hash vs. Archiv) – Vorschlag: Hash in DB, Rohdatei im Server-Dateiarchiv (A03).
- `provider.kind` im Prototyp pauschal „mixed“; wird aus `access` abgeleitet.

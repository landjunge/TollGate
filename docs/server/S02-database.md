# S02 – Datenbank implementiert (`tollgate.providerdb`)

Paket `src/tollgate/providerdb/` setzt A01 um (SQL jetzt dort, Prototypen lesen von dort):
- `sql/provider-db-v1.sql` (Kern), `-ops.sql` (Hausmeister-Tabellen), `-sync.sql` (nur Client-Kopie), **`-server.sql`** (nur Server: `change_log`/`revision` unveränderbar per Trigger; ein Client darf bei Neuabgleich seine Tabellen neu schreiben).
- Neu gegenüber dem Entwurf (Härtung): `status` nur `official|measured|derived|unknown`; **`amount IS NULL` ⇔ `status='unknown'`** (unbekannt ist immer NULL, nie geschätzt) – der importierte Datensatz erfüllt beides.
- `store.py`: `connect` (WAL, Fremdschlüssel, `synchronous=FULL` auf dem Server), `init_schema` (leere DB anlegen, **neueres Schema verweigern** `SchemaTooNew`, ältere → Migration S06), `open_revision` (eine atomare Änderungsmenge = eine Revision, bei Fehler vollständiges Zurückrollen), `update_price` (schließt/öffnet in einer Revision, **keine leeren Revisionen**), `delta`, `price_as_of`, `current_rev`.
- Server erhält beim Anlegen eine `epoch` (A04, Wiederherstellungs-Erkennung).

Tests `tests/test_providerdb.py` (11): WAL/FK, eine offene Zeile je Preisschlüssel (Variante erlaubt), Unbekannt/NULL und Statusmenge, Revision + Verlauf + Delta, unveränderter Preis = keine Revision, Unbekannt erfassen/auflösen, Absturz mitten im Stapel hinterlässt nichts, Verlauf unveränderbar (Server) **mit Gegenprobe Client**, neueres Schema verweigert und unangetastet, Leser sieht während Schreiben konsistenten Stand, vier parallele Schreiber → lückenlose Revisionen 1…41. **Gegenprobe der Tests:** ohne Unique-Index und ohne NULL-Regel schlagen zwei Tests an.
Offen: Migrationen (S06), Import (S03), konkrete API (S04).

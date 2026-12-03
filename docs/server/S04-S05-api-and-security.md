# S04/S05 – Server-API und Zugriffsschutz (`tollgate.providerdb.server`)

Start: `python -m tollgate.providerdb.server --data-dir DIR [--host H --port P] [--bootstrap-admin ID]` (Standard 127.0.0.1:8788; auf dem vServer 172.18.0.1:8788 hinter Caddy, Vorlage `tollgate-server.service`). Dateien in `DIR`: `provider.db` (Tarifdaten) und `auth.db` (Principals + Audit, nie synchronisiert, Modus 0600).

## Routen (alle außer `/v1/health` verlangen `Authorization: Bearer <id>:<secret>`)
| Route | Recht | Inhalt |
|---|---|---|
| `GET /v1/health` | offen | `{ok, schema}` – nichts weiter |
| `GET /v1/sync/bundle?since&fetch_since&event_since&max_revs` | `sync.read` | A04-Paket (Hash, Epoche, Schema, nach Revisionen seitenweise) |
| `GET /v1/providers`, `/v1/prices`, `/v1/changes`, `/v1/events` | `data.read` | aktuelle Daten, Änderungen, Ereignisse |
| `GET /v1/held`, `POST /v1/held/{id}/release|reject` | `held.release`/`held.reject` (operator, admin) | zurückgehaltene Änderungen; Freigabe schreibt Revision `manual:<id>` + Ereignis; **veraltete Änderung → 409**, nicht zweimal |
| `POST /v1/admin/principals`, `POST /v1/admin/principals/{id}/revoke` | `token.manage` (admin) | Token anlegen (einmal angezeigt) / sofort sperren |
Kein öffentlicher Schema-Browser (`/docs`, `/redoc`, `/openapi.json` → 404). Fehlertexte laufen durch `redact_secrets`.

## Implementierte Schutzmaßnahmen (A05)
Token `id:secret` (192 Bit) nur als scrypt-Hash mit Salt; zeitkonstanter Vergleich, unbekannte IDs kosten dieselbe Rechenarbeit; Rollen reader/operator/admin, **verweigern ist Standard** (jede Route, Test iteriert alle Routen); Widerruf wirkt sofort; Audit append-only (Trigger), ohne Token/Secret; Tarif-DB und Pakete enthalten keine Schlüssel/Token/Hashes. TLS endet am Reverse-Proxy (Caddy) – **nicht** in diesem Paket getestet (S07/S08). Keine Drosselung.

## Module
`providerdb/sync.py` (Server-Paket, Client-Übernahme atomar, `client_sync`, `reset_for_resync`), `providerdb/security.py` (Principals, Rollen, Audit, Token-Datei-Modus), `providerdb/held.py` (Freigabe/Ablehnung), `providerdb/server.py` (FastAPI).

## Tests (`tests/test_providerdb_server.py` 8, `tests/test_providerdb_sync.py` 8)
Jede Route ohne Token = 401, falsches Token = 403; kein Schema-Browser; Rollen erzwungen; **Ende-zu-Ende über HTTP**: Client-Kopie = Server (Preisliste identisch), danach Preisänderung → zweiter Sync identisch; Freigabe mit Akteur in Revision/Ereignis/Audit, nicht zweimal, **veraltete Freigabe 409**; Token anlegen/sperren/ungültige Eingaben; **kein Secret** in Antworten, Audit, Datenbanken (Kontrollprobe, `auth.db` 0600). Sync: Erst-/Folgeabgleich, idempotent, Offline behält Kopie und vermerkt Fehler, beschädigtes Paket abgelehnt, Absturz mitten in der Übernahme → Rollback, seitenweise + Seitengrenze **mit Gegenprobe (ohne Maskierung)**, Epochenwechsel → Voll-Neuabgleich, neueres Schema verweigert, Paket enthält nur öffentliche Tabellen. **Gegenproben der Tests:** Auth von einer Route entfernt → Test schlägt an; Token ins Audit geschrieben → Test schlägt an.

## Offen
- TLS/Proxy, Dienststart, Sicherungen: S06/S07; Abnahme S08.
- Hausmeister-Schreibzugriff läuft intern (U-Aufgaben), nicht über HTTP.
- `held.release` unterstützt nur Preise (weitere Tabellen mit U05).

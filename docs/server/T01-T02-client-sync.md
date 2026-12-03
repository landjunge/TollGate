# T01/T02 – Serveranbindung, lokale Datenhaltung, Offline-Betrieb (`tollgate.providerdb.client`)

**Konfiguration** `<TOLLGATE_HOME>/User/provider_sync.json` (Standard: aus):
`{"enabled": true, "server_url": "https://…", "token_env": "TOLLGATE_SYNC_TOKEN", "token_file": "/pfad/0600", "times_per_day": 3, "sync_on_start": true}`.
Token nur aus Umgebungsvariable oder **Datei mit Modus 0600** (andernfalls Konfigurationsfehler, kein Abruf); er steht nie in der Konfiguration, der lokalen Datenbank oder im Log. `server_url` muss **https** sein (Klartext-http nur für Loopback). 4AllPass als Token-Quelle: offen (Abgleich).

**Lokale Kopie** `<TOLLGATE_HOME>/User/provider.db` – gleiches Schema wie der Server (Client-Variante mit `sync_state`). TollGate liest **nur** diese Kopie; der Server ist optional.
**Synchronisation:** automatisch beim Start (wenn aktiviert) und `times_per_day`-mal täglich (Standard 3, Daemon-Thread im TollGate-Server) sowie **manuell** (`POST /v1/provider-data/sync`, admin). Immer nur ein Abgleich gleichzeitig. Inkrementell über die Revisionsnummer, seitenweise, atomar; **Wiederherstellung des Servers (neue Epoche) wird erkannt und automatisch durch einen Voll-Neuabgleich geheilt.** Fehler (Netz, Server, Token, Konfiguration) werden **gespeichert und angezeigt, nie geworfen**, und lassen die Kopie unverändert.
**Aktualitätsanzeige:** `GET /v1/provider-data/status` → `last_ok_at`, `age_s`, `consecutive_failures`, `last_error`, `stale_warning` (> 7 Tage oder nie). Alter ist **Information, blockiert nie** einen Aufruf.
**Lesen (aus der lokalen Kopie, auch offline):** `GET /v1/provider-data/prices|models|events` (Consumer-Authentisierung wie übrige `/v1`-Routen).

## Tests (`tests/test_provider_client.py`, 10; echter Loopback-HTTP-Server in einem Thread)
Erstabgleich über HTTP (451 Preise, 135 Modelle, identisch zum Server), inkrementell inkl. Ereignisse, **Server aus → Kopie lesbar, Fehler gezählt**, Alter-Warnung nur Information, falsches Token (HTTP 403) und Token-Datei 0644 werden vermerkt statt geworfen, http zu fremdem Host abgelehnt, **Server-Wiederherstellung heilt sich selbst**, Token nicht in Kopie/Konfiguration, Autosync läuft beim Start nur wenn aktiviert, TollGate-Routen inkl. manuellem Abgleich und Lesen bei abgeschaltetem Server.
Beim Schreiben der Tests gefunden und behoben: **Wettlauf bei gleichzeitiger Erstöffnung** (zwei Prozesse legten das Schema gleichzeitig an → Fehler); Prüfung jetzt innerhalb der Sperre, Test mit Gegenprobe in `test_providerdb.py`.

## Offen
- Keine Oberfläche (T07); keine Verwaltung der Konfiguration in der UI.
- Token-Bezug aus 4AllPass (T03); bis dahin Datei/Umgebungsvariable.
- Kein Test gegen den echten vServer-Zugang (nur Loopback auf dem Server selbst möglich; ein Tunnel ist verboten); öffentlicher https-Zugang folgt, sobald die Caddy-Route abgestimmt ist.

# S08 – Abnahme Serverdatenbank/API (Stand 2026-12-03)

**Betriebsstand:** `tollgate-server` läuft auf dem vServer als **Benutzerdienst** (`systemctl --user`, Benutzer `daniel`), gebunden an **127.0.0.1:8788** (nicht öffentlich; kein Eingriff in Caddy/root/andere Dienste), Release `b7b25c1` (`~/.local/share/tollgate-server/{releases,current,data,backups}`), Neustart bei Fehler, Start nach Reboot (linger + `enable`), täglich 03:30 Sicherung per Timer. Erster Admin-Token liegt nur als 0600-Datei `admin.token` auf dem Server. Öffentlicher Zugang (Caddy-Route, TLS) ist **noch nicht eingerichtet** (Abgleich mit 4AllPass offen) – Ein Zugang von außen besteht noch nicht (SSH-Portweiterleitung ist auf dem vServer verboten).

**Abnahmeskript** `scripts/provider_server_acceptance.py` (auf dem Server ausgeführt, 12/12 PASS): Health offen und minimal; ohne Token 401 / falsches Token 403 auf allen Datenrouten; kein Schema-Browser; **451 Preiszeilen der API = Datensatz (Inhalt, nicht nur Anzahl)**; Unbekannt bleibt NULL; Sync Server → frische Client-Kopie identisch; Offline: Kopie lesbar, Fehler vermerkt; Status ohne Warnungen mit Ressourcenwerten; Sicherung geprüft und einzelne Datei; Wiederherstellung in Testdatei = Datensatz mit neuer Epoche; Token nicht in Daten/Paket.

**Weitere Live-Nachweise auf dem Server:** `kill -9` → Dienst startet selbst neu, Token weiter gültig (Bootstrap läuft nicht erneut); Journal enthält den Token **0-mal**; nur 127.0.0.1:8788 lauscht; Ressourcen im Leerlauf ≈ 72 MB RSS, DB 0,7 MB, 82 % Platte frei; **echte Wiederherstellung** (Dienst stoppen → `restore` der Sicherung → starten): Daten identisch, Epoche gewechselt (`epoch-e3c3…` → `epoch-4e79…`), Rev 1, Token weiter gültig, alte Datei als `provider.db.before-restore` behalten.

**Beim Betrieb gefundener Fehler (behoben, PR #74):** Sicherungen ließen `-wal`/`-shm` neben der Datei liegen (Kopie blieb im WAL-Modus). Lokale Tests hatten es nicht geprüft; jetzt Test mit Gegenprobe, Server auf `b7b25c1` aktualisiert und neu abgenommen.

**Gesamttests:** 583 + neue (Backup/Ops/Migration, Server, Sync, Import) in CI 3.11/3.12 grün.

## Offene Punkte (nicht bestanden / nicht geprüft)
1. **TLS und öffentlicher Zugang** nicht geprüft/eingerichtet (Caddy gehört 4AllPass). **Bis dahin gibt es keinen Clientzugang von außen:** SSH-Portweiterleitung ist auf dem vServer verboten (`administratively prohibited`, am 2026-12-03 geprüft); der Dienst ist nur auf dem Server selbst erreichbar.
2. `auth.db` nicht verschlüsselt gesichert; Timer sichert nur `provider.db` (S06).
3. Migrationen nur mechanisch getestet (keine echte Version 2 vorhanden).
4. Keine Last-/Dauerprüfung; Firewall/fail2ban-Konfiguration nicht gelesen (kein root).
5. Quellen ohne `content_sha256` (R05) – wird in U01 behoben.
6. Alte Releases im Ordner `releases/` werden nicht automatisch aufgeräumt (manuell, kleine Menge).

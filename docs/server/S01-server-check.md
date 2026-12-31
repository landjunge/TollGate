# S01 – Debian-Serverumgebung: Prüfung und Vorbereitung (Stand 2026-12-03)

Methode: **nur lesende Befehle** über SSH ohne root-Rechte; keine Änderung am Server. Abgleich mit dem internen Serverinventar und dem Muster der ThreadDesk-Unit. Angaben zu anderen Diensten, offenen Ports, Rechten und Schutzmaßnahmen des Hosts stehen nicht in diesem öffentlichen Dokument. Keine Schlüsselwerte erhoben.

## Befund
| Punkt | Ergebnis |
|---|---|
| System | Debian 13 (trixie), Kernel 6.12.101, x86_64, 8 CPU, 16 GB RAM (≈ 10 GB Cache, ≈ 4,5 GB frei), Datenträger 314 GB, 15 % belegt (258 GB frei), Betriebszeit 6 Tage, Last ≈ 0,3 |
| Python | 3.13.5 (TollGate verlangt ≥ 3.11 ✔), `venv` vorhanden, **kein `pip` im System** (venv bringt eigenes mit; `uv` liegt unter `~/.local/share/uv`), SQLite-Bibliothek 3.46.1 (WAL ✔), **kein `sqlite3`-CLI** → Backups per Python-`backup()` oder `VACUUM INTO` |
| Frei | Ports 8788–8790 (Vorschlag TollGate: 172.18.0.1:8788, gleiches Muster wie ThreadDesk) |
| TollGate | **nicht installiert** (kein Verzeichnis, kein Prozess, kein Benutzer) |
| Backups | kein Benutzer-Cron, kein Sicherungsverzeichnis für Dienste; `/var/backups` nur Systemstand. Es gibt **kein** vorhandenes Muster für Datenbank-Sicherungen |

## Bewertung
Ressourcen reichen sehr weit über den Bedarf hinaus (Tarifdatenbank ≈ 1 MB, Delta ≈ 21 KB, ein Aufruf alle paar Stunden je Client). Das vorhandene **Betriebsmuster** (systemd-Unit unter eigenem Dienstbenutzer, `UMask=0077`, `NoNewPrivileges`, `PrivateTmp`, Bindung an die Docker-Bridge, TLS durch Caddy) passt 1:1 für `tollgate-server`.

## Vorbereitung (geplant, noch **nicht** ausgeführt – braucht Freigabe)
1. Verzeichnis `~/.local/share/tollgate-server/{releases,data,backups}` (0700), `current` → `releases/<commit>`, eigene venv aus dem gepinnten Commit (kein Ad-hoc-Wrapper-Skript, Fehler W02 des ThreadDesk-Servers nicht wiederholen).
2. Unit `tollgate-server.service` (Vorlage: `docs/server/tollgate-server.service`, nicht installiert): eigener Dienstbenutzer, `UMask=0077`, `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=strict` mit Schreibrecht nur auf das Datenverzeichnis, `Restart=on-failure`, Bindung 172.18.0.1:8788, Umgebungsdatei mit 0600 nur für Token-Pfade (keine Schlüssel in der Unit).
3. **Caddy-Route** (öffentlicher Zugang über einen Pfad der bestehenden Adresse oder einen eigenen Namen): das Caddyfile gehört 4AllPass → Änderung nur nach Abgleich mit dem 4AllPass-Stand, additiver Block, vorher Sicherung und `caddy validate`; bis dahin Test nur auf dem Server selbst (SSH-Portweiterleitung ist dort verboten, später geprüft 2026-12-03).
4. Sicherung: Python-basiertes `backup()` per systemd-Timer (S06), Ablage außerhalb des Datenverzeichnisses, verschlüsselt für `auth.db` (A05).
5. Journal-Grenze für den Dienst prüfen (S07), Gesundheitsendpunkt und Alarm.

## Offene Punkte
- Ob der öffentliche Name/Port für TollGate bei 4AllPass vorgesehen ist (DNS noch nicht eingerichtet).
- Echte Installation erst mit S02/S04 (nichts Lauffähiges vorhanden); S01 gilt als erfüllt, wenn Befund und Vorbereitungsplan belegt sind, die Ausführung folgt in S07.

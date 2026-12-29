# TollGate – Verzeichnisse, Installation und Rückfall

Vorbereitung für die Einzelabnahme mit 004. Der Zweig enthält aufrufbare
Funktionen für den Paketbau und eine isolierte Probe. Keine automatische
Installation, kein Startdienst und keine zweite Sync-Strecke.

## Datenzuordnung

| Aufgabe | Ziel und Schutz |
|---|---|
| Mac-Anwendung | /Applications/TollGate.app. Die Sperre desktop.lock im Family-Supportordner belegt kein Nutzerprofil. |
| Desktop | TOLLGATE_HOME vor GNOM_WS vor portabler Auswahl. Einstellungen benennen den Elternordner von User. Desktop-Standard bei neuer Installation unter Library/Application Support/KiraBridge Family/TollGate auf macOS oder unter dem absoluten XDG_DATA_HOME, sonst ~/.local/share, jeweils mit KiraBridge Family/TollGate unter Linux. |
| Bestehendes Profil | ~/.tollgate/User bleibt erhalten. Ein belegtes Family-Profil hat Vorrang vor leerem Altordner. Zwei belegte, physisch verschiedene User-Verzeichnisse oder defekte direkte Profilverknüpfungen stoppen die automatische Wahl. Bei zwei leeren Varianten bleibt ein vorhandenes ~/.tollgate erhalten. Nichts kopieren oder zusammenführen. |
| Private Dateien | User enthält Schlüsselkonfiguration, keys_usage.json, accounting.db mit WAL, workflow_control und provider_sync.json. provider.db ist dort die lokale Kopie. Bestehende Rechte einzeln prüfen. scripts/profile.sh setzt für Neuanlagen umask 077. WS-gnom-hub-v1 nur nach expliziter Wahl. |
| Debian | B = ~/.local/share/tollgate-server im Dienstkonto. B/data/provider.db führt, B/data/auth.db bleibt privat. B/backups getrennt vom Programm. Server und Hausmeister erhalten denselben absoluten Datenordner. Fehlende Bestände beim normalen CLI-Start abbrechen. Nur expliziter Server-Bootstrap darf einen leeren Ordner initialisieren. Der Hausmeister benötigt keine Auth-Datei. |
| Synchronisation | Nur vom Server zur lokalen Kopie. Die Rolle ergibt sich aus dem Server-Epoch bzw. der Client-Tabelle sync_state. Widersprüche ablehnen. Keine Ableitung von Nullverbrauch aus fehlenden persönlichen Daten. |

## Paketvertrag

Die Funktionen in packaging_tools/release.py setzen ein exklusives Wartungsfenster,
vertrauenswürdige, vorab geprüfte Eingaben und ein separates Freigabeprotokoll
voraus. Alle Pfade als absolute, normalisierte Pfade des geprüften Zielkontos
übergeben. Vorher Besitzer, Rechte, nicht beschreibbare Fremdpfade und
Symlinks bis zum aufgelösten Ziel prüfen. Keine Ausführung als root.
Prüfsummen aus einem unabhängig geprüften Beleg verwenden. tree_id erfasst
relative Namen, Modus, Linktexte und Dateiinhalte, keine ACL oder Eigentümer.
Es ersetzt weder eine Signatur noch eine Sicherung.

* **Mac.** Für ein neues Installationspaket den vorhandenen Builder mit
  TOLLGATE_BUNDLED_RUNTIME verwenden. Eingeschlossenes Python 3.14 mit allen
  Abhängigkeiten, Backend-Quellen und intern auflösbaren Links voraussetzen.
  Entwicklungsvarianten mit externer Laufzeit bleiben für Tests möglich.
  switch_mac prüft den erwarteten Ist-Zustand, die freigegebene Zielprüfsumme,
  codesign und backend_host.py --check vor dem Wechsel. Eine bereitgestellte
  .TollGate-…-Kopie neben TollGate.app wird bei Erstinstallation umbenannt,
  sonst atomar getauscht. Gleicher Stand wird erneut geprüft. Rücktausch mit
  umgekehrten Prüfsummen. Für den früheren externen Stand zusätzlich
  legacy_rollback=(tree_id der alten venv, SHA256 des aufgelösten Interpreters)
  aus der Sicherung verlangen. Vorher auch den alten Checkout sichern.
* **Mac-Sync.** mac_agent erzeugt im Speicher aus der geprüften bisherigen
  LaunchAgent-Konfiguration die neue Variante. Label, Zeitplan, bisherige
  Sicherheitsprüfungen und Befehl bleiben erhalten. Interpreter und importierte
  Quellen kommen aus der installierten App. Inhalt weder im Bericht noch im
  Log ausgeben. Die vorhandene Konfiguration separat sichern und im Rückfall
  gemeinsam mit der alten App und dem Checkout wiederherstellen.
* **Debian.** Das neue Paket benötigt neben dem Produkt-Wheel alle transitiven
  Wheels für Debian/Python 3.13 und ein extern verifiziertes Manifest
  (Dateiname auf SHA-256). stage_debian(B, wheelhouse, pins, python) legt
  unter releases eine venv ohne Übernahme alter site-packages an. Lokale
  Installation mit --no-index --no-deps, danach pip check und Importprobe.
  Wiederholung prüft das bestehende Verzeichnis und seinen Beleg. Unvollständige
  oder geänderte Kandidaten bleiben zur Prüfung stehen. Keine automatische
  Löschung. Die venv am endgültigen Pfad belassen. Im späteren Betrieb
  Bytecode-Schreibzugriffe auf den geprüften Releasebaum vermeiden.
  switch_debian(B, ziel, erwartetes_bisheriges_ziel, ziel_hash) setzt
  ausschließlich current per atomarem Linkwechsel. Bei Erstinstallation ist
  das erwartete Ziel None. Vorigen Pfad und Hash separat aufbewahren. Zum
  Rückfall dieselbe Funktion mit vertauschten Zielen und altem Hash verwenden.
  Dienstkonfiguration, Daten, Backups und Timer werden dabei nicht verändert.

## Isolierte Probe

tests/test_profile_release.py mit Python >= 3.11 unter einem privaten Testkonto
ausführen. Python 3.13 mit venv und ensurepip im PATH ist für die vollständige
Offline-Probe erforderlich. Die Tests erzeugen temporäre Nutzerordner,
SQLite-Testdatenbanken, App-Attrappen und minimale Test-Wheels. Der Mac-Test
ersetzt externe Signatur- und Interpreterbefehle durch Testfunktionen.
Die Betriebssystemoperation für den Tausch wird tatsächlich ausgeführt.
Die Debian-Probe installiert echte lokale Test-Wheels, prüft fehlende
Abhängigkeiten, Erstinstallation, Wiederholung, Wechsel, Rückfall und Drift.
Ein übersprungener Python-3.13-Test gilt nicht als Abnahme.

## Abnahme mit 004 nach gesonderter Freigabe

1. Freigegebenen Git-Stand, CI, Paketlisten, Signaturen, Laufzeit, Dienstkonto,
   tatsächliche Startbefehle und eindeutige Datenpfade je Rechner protokollieren.
   Echte Pakete zunächst im isolierten Zielkonto zweimal installieren, aktualisieren
   und zurücksetzen. Ausstehend sind insbesondere die Einbindung in PKG/DEB und
   das geprüfte vollständige Wheel-Manifest für den Zielhost.
2. Exklusiven Leerlauf aller Nutzer und Schreiber bestätigen. Sicherungen von
   App, Agent, Checkout, venv, current, Diensteinheiten und privaten Profilen
   mit Rechten erstellen. Konsistente SQLite-Sicherung einschließlich aller
   WAL-Änderungen und separate Sicherung der Auth-Daten verifizieren.
   Wiederherstellung an isolierter Kopie belegen. Keine Ausgabe von Geheimnissen.
3. Jeweils nur ein Produktziel wechseln. Startpfade, laufenden Prozess, Einzelinstanz,
   Benutzeridentität und Lesezugriff prüfen. Sichtprüfung auf dem Mac mit vorhandenen
   und fehlenden Abrechnungsdaten in Testprofilen. Keine Modellanfrage.
4. Preisstand über Epoch, Revision, Zeilenzahl und sortierten Preis-Hash vergleichen.
   Bestehende Sync-Zuordnung und Zeitpläne kontrollieren. Fehlende oder unlesbare
   Daten müssen als unbekannt erkennbar sein. Bei Abweichung abbrechen, Programm
   samt zugehöriger Startkonfiguration zurückstellen und erneut prüfen.
   Daten nur nach eigener Freigabe und Abgleich seit der Sicherung zurückspielen.

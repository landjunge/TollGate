# T09 – Abnahme TollGate-Integration (Stand 2026-12-03)

**Gesamtsuite:** 667 Tests bestanden, 1 übersprungen (`qc_providers` ohne `jsonschema`), inkl. der Browserprobe mit echtem Chrome (headless) – lokal; CI Python 3.11/3.12 je PR grün. Basis vor Beginn: 539.

## Kriterien → Nachweis
| Kriterium (A07) | Nachweis | Ergebnis |
|---|---|---|
| T01/T02 Synchronisation automatisch + manuell, Offline, Alter | `tests/test_provider_client.py` (10, echter Loopback-HTTP) + Ende-zu-Ende-Kette | erfüllt |
| T03 Anbieter/Modelle/Abos/Zugänge, Schlüssel nur in 4AllPass | `tests/test_accounting.py` (Referenzen statt Schlüssel, Scan negativ mit Kontrollprobe) | erfüllt für die Datenhaltung; **4AllPass-Anbindung selbst (Token-/Schlüssel-Abruf) nicht umgesetzt** |
| T04/T05 Kosten je Abrechnungsart, tatsächlich/geschätzt/unbekannt getrennt | 9 Abrechnungseinheiten gegen unabhängige Rechnung; Güte-Übertragung; Unbekannt über die ganze Kette (`test_integration_chain.py`) | erfüllt für Token/Zeit/Bild/Anfrage/Suche; `character`/`credit`/`month` bewusst *unbekannt* |
| T06 Limits, Warnungen, Sperren | Richtlinien-Tests, harte Sperre nur auf Wunsch des Eigentümers, Alarm einmalig; Integrationskette | erfüllt; **nicht in den Admit-/Invoke-Pfad verdrahtet** |
| T07 UI-Struktur wie KiraBridge | Struktur-/Logiktests, **Browserprobe 9/9**, Screenshots geprüft | erfüllt als Web-Nachbau; gemeinsame native Komponenten nicht wiederverwendbar (siehe T07-Dok) |
| T08 Auswertungen inkl. Kosten je Erfolg | Berichtstests, Routen | erfüllt; Daten nur, soweit Nutzung gemeldet wird |
| T09 Funktions- + Integrationstests, Dokumentation | `tests/test_integration_chain.py` (3), diese Datei, `docs/server/T0*-*.md` | erfüllt |

**Integrationskette** (`tests/test_integration_chain.py`, echte Komponenten über Loopback, nur die externe Quelle ist eine aufgezeichnete Fixture): Quelle → Hausmeister → Server-DB → HTTP-Sync → lokale Kopie → Kostenberechnung → Verlauf/Richtlinien → Berichte → UI-/API-Routen. (1) Preisänderung der Quelle wandert bis in die Kosten des nächsten Aufrufs; der alte Aufruf behält seinen Preis; harte Sperre/Warnung; Kosten je Erfolg inkl. fehlgeschlagenem Versuch. (2) **Server und Quelle ausgefallen:** Kopie, Kostenberechnung, Routen und Seite arbeiten weiter, Fehler gezählt. (3) **Unbekannt bleibt unbekannt** über die ganze Kette (Untergrenze statt 0; Sperre des Eigentümers greift auf die Untergrenze).

## Beim Abnahmetest gefundene und behobene Fehler
1. **Sync-Paket mit Hausmeister-Preisänderung scheiterte am Client** (`FOREIGN KEY constraint failed`: `change_log.fetch_id` verweist auf eine `source_fetch`-Zeile, die im selben Paket erst später übernommen wird). Weder die Prototypen noch die Einzeltests hatten das gezeigt, weil bisher keine Änderung mit Abrufnachweis repliziert wurde; erst die Kette hat es entdeckt. Behoben (`defer_foreign_keys`), Regressionstest in `test_providerdb_sync.py` schlägt ohne die Korrektur an.
2. Auf dem Server lief bisher nur die Serverhälfte; Clients waren nicht betroffen, es gab keinen Datenverlust.

## Offene Mängel (bleiben für G06 einzeln stehen)
1. **4AllPass-Anbindung** (Token-/Schlüsselbezug, Zugangstyp) nicht umgesetzt; Referenzen werden nur gespeichert.
2. **Nutzungserfassung nicht verdrahtet:** weder Admit/Invoke noch `agent_events` speisen `accounting.db`; Einspeisung nur über `POST /v1/accounting/usage`. Dadurch zeigt die Oberfläche ohne externe Meldungen keine Verbrauchsdaten.
3. **Anbieter-Guthaben-/Verbrauchsabfragen** (Adapter `read_usage`, A02) nicht angebunden; Guthabenstände manuell.
4. **Parallele Agenten:** Kostenobergrenze/Quote für `workflow_control` existiert (A06-Prototyp), ist aber nicht als Produktcode integriert; Test folgt in G03.
5. `character`-Einheit mehrdeutig; Kalenderfenster/Reset-Zeitpunkte nur als Quelltext.
6. Kein öffentlicher https-Zugang zum Server (Caddy gehört 4AllPass); Clientzugriff von außen derzeit **nicht möglich** (SSH-Portweiterleitung auf dem vServer verboten, Caddy-Route fehlt) – blockiert den ersten echten Clientabgleich.
7. UI: keine Diagramme; Einstellungen nur je Browser-Speicher; README noch nicht aktualisiert (Vorhaben für G06).

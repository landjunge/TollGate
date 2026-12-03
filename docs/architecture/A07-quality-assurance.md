# A07 – Qualitätssicherung (Modul-/Integrationstests, Abnahmekriterien)

Grundlage: A01–A06, R05/R07 (Datenqualität), B-Befunde. Artefakt: `tests/test_architecture_prototypes.py` (läuft in der bestehenden CI, `pytest -q`).

## Testregeln (gelten für alle Pakete)
1. **Kein Netzwerk, keine echten Schlüssel** in Tests; Quellen über aufgezeichnete Fixtures, Server über lokale SQLite-Datei bzw. Test-App. Echte Quellenabrufe nur in der Abnahme (G01) und markiert (`live`).
2. **Gegenprobe (Negativkontrolle)** für jede Sicherheits-/Konsistenzprüfung: der Test muss nachweislich anschlagen, wenn die geschützte Eigenschaft entfernt wird (Erfahrung A04: ein unempfindlicher Test hat den `variant`-Fehler verdeckt; A06: ein leerer Test 2 wurde nur durch Prüfung der Testdaten entdeckt). Neue Tests nennen ihre Gegenprobe.
3. **Testdaten prüfen:** ein Test, der auf einen Datensatz-Fall wartet (unbekannter Preis, mehrere Varianten), prüft zuerst, dass der Fall existiert, sonst erzeugt er ihn auf einer Kopie.
4. Deterministisch: feste Uhr (injizierbar), keine Reihenfolgeabhängigkeit, Threads nur mit eindeutig erwartetem Ergebnis.
5. Bestehende Verträge sind unantastbar: `test_workflow_control_*`, `agent_events`, Stop-only, `gateway/admit` fail-closed laufen unverändert grün (Basis: 539 Tests, Stand a98b2ea).

## Ebenen
| Ebene | Inhalt | Wo / Wann |
|---|---|---|
| Modul | je Baustein: DB-Schema (Constraints, Unique-Index, FK, `change_log`), Adapter-Vertrag (`describe/status/execute/propose_quote/extract_usage/read_usage`), Hausmeister-Stufen (Extraktion, Validierung, Plausibilität, Diff), Sync (Bundle, Hash, atomares Anwenden), Preisdienst, Rollen/Auth | `tests/test_*` je Modul, jeder Push |
| Vertrag | Datensatz gegen `tollgate-provider-data-v1` (JSON Schema 2020-12); Adapter-Konformität für **alle** registrierten Anbieter; `workflow_control` ↔ Quote-Vorschlag | `qc_providers.py`, Adapter-Suite, jeder Push |
| Integration | Quelle → Hausmeister → Server-DB → Sync → lokale Kopie → Preisdienst → `reserve/settle`; API gegen echte App in-process | eigene Suite, jeder Push; Live-Variante nur G01 |
| Fehlerfälle | Quelle/Server aus, beschädigtes Bundle, Absturz mitten in Übernahme, Restore/Epoche, Schema zu neu, parallele Reservierung, Überschreitung | in jeder Ebene, Pflicht in S08/U08/G05 |
| Regression | Gesamtbestand (539 Tests) + Architektur-Gate | CI Python 3.11/3.12 |
| UI | Browserprobe vorhandener Kopf/Layout (`dashboard_header_browser_probe.py`) + Struktur-Test (Sidebars, Persistenz, Tabs) | T07/G06; abgleichen mit KiraBridge-UI |

## Abnahmekriterien je Paket (messbar)
**S Server** – S02: Schema aus `provider-db-v1*.sql` läuft auf SQLite WAL ohne FK-Fehler; Unique-Index erzwingt eine offene Zeile je Schlüssel. S03: Import des Datensatzes: 13/13 gültig, Zeilenzahlen = Quelle, `unknown` bleibt `NULL`, Stichprobe OpenRouter = 0 Abweichungen. S04: jede Route authentisiert (deny by default), Antwortschema geprüft, Sync-Endpunkt liefert Bundles mit Hash. S05: alle 11 Sicherheitsprüfungen aus A05 gegen die echte API. S06: Backup → Restore → Fingerabdruck identisch; Migration vorwärts mit Prüf-Summen, Rückfall dokumentiert. S07: Dienststart nach Neustart, Health-Endpunkt, Logs ohne Schlüssel, Ressourcenwerte erfasst. S08: Integritäts-, Schnittstellen-, Sicherheits- und Restore-Test mit Protokoll.
**U Updates** – U01: je Anbieter ein Adapter, austauschbar ohne Änderung am Kern. U02: Zeitplan je Quelle, manueller Auslöser. U03: Erkennung neuer/geänderter/abgeschalteter Modelle auf Fixtures. U04: Validierung weist unvollständige Daten ab; Plausibilitätsgrenzen (>+300 %/<−50 %) halten Änderungen zurück. U05: jede Übernahme erzeugt genau eine Revision, `change_log` lückenlos. U06: Quelle aus → letzte gültige Daten bleiben, `stale`-Flag gesetzt. U07: Ereignisse sichtbar in TollGate. U08: Fehlerfälle + Historie getestet. **Voraussetzung (offener Mangel R05):** Rohabruf mit `content_sha256` statt Zusammenfassung; erst dann gilt T2 als belegt.
**T TollGate** – T01/T02: Sync automatisch + manuell, Offline-Betrieb ohne Fehler, Alter angezeigt, blockiert nie. T03: Anbieter/Modelle/Abos/Zugänge verwaltbar, Schlüssel nur in 4AllPass (Scan negativ). T04/T05: Kosten je Abrechnungsart; tatsächlich/geschätzt/unbekannt getrennt (nie zusammengerechnet). T06: Limits, Warnungen, Sperren über `workflow_control`; keine neuen Drosselungen ohne Auftrag. T07: UI-Struktur wie KiraBridge (Kopf, Fenstersteuerung, Sidebars einklappbar/breitenverstellbar, Einstellungen persistent). T08: Kosten pro erfolgreicher Aufgabe nur aus gemeldeten Ergebnissen. T09: Funktions- + Integrationstests.
**K KirOS** – K01–K08: TollGate liefert nur lesend Kosten/Ressourcen (`compare/bound/quota`), KirOS entscheidet; Rückmeldung (`outcome`) idempotent; keine Änderung an Budgetprüfung in KiraBridge ohne Abgleich.
**G Gesamtabnahme** – G01 End-to-End mit Live-Quelle (markiert). G02 Schlüssel-Scan über Tarif-DB, Bundles, Logs, Audit: 0 Treffer, Gegenprobe positiv. G03 Parallelität/Reservierung/Unbekannt/Ausfall. G04 KirOS-Zusammenspiel. G05 Offline/Ausfall/Backup/Migration/Wiederanlauf. G06 UI-Konsistenz, Regression grün, GitHub-Doku, Testnachweise, **offene Mängel einzeln aufgelistet**; Abschluss nur bei erfüllten Kriterien.

## Berichtswesen
Jede Aufgabe schreibt: Kriterium → Test → Ergebnis (PASS/FAIL, Zahl), Quelle (Commit), offene Punkte. Nicht ausgeführte oder nur teilweise belegte Kriterien werden als solche markiert, nie als bestanden gezählt.

## Stand der Prüfungen (Architekturphase)
`pytest tests/test_architecture_prototypes.py`: 6 Tests (Datenbank, Adapter, Hausmeister, Sync, Sicherheit, Integration) grün, `qc_providers` benötigt `jsonschema` (übersprungen, wenn nicht installiert). **Gegenprobe des Gates:** eine absichtlich eingebaute Rechte-Lücke (Reader darf Freigaben) lässt den Test fehlschlagen.

## Offene Mängel
- Das Gate prüft Prototypen, nicht Produktcode; es wird mit S/U/T durch echte Modultests ersetzt bzw. ergänzt.
- Kein Last-/Dauertest definiert (nur Ressourcenwerte in S07).
- UI-Test hängt an der laufenden KiraBridge-UI-Entwicklung (Abgleich in T07).

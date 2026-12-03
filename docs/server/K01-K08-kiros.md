# K01–K08 – KirOS-Integration (TollGate-Seite)

Umsetzung des Vertrags `docs/contracts/kiros-tollgate-v1.md` in `tollgate.accounting.kiros` + Routen `/v1/kiros/*` (PR siehe Board). **Abgleich mit KiraBridge/KirOS:** Stand gelesen (`kiros_api.py`, `docs/KIROS-API.md`; die Fassade liefert Agenten/Schlüssel/Modelle/Budgetprüfung aus KiraBridge, KirOS ruft den Daemon über MCP). Keine Änderung dort; Arbeitsbaum von KiraBridge enthält fremde, uncommittete Änderungen und wurde nicht berührt.

| K | Inhalt | Nachweis (`tests/test_kiros_contract.py`, 9) |
|---|---|---|
| K01 Schnittstelle | versionierter Vertrag, HTTP, Consumer-Auth, Idempotenz | HTTP-Rundlauf: KirOS fragt → entscheidet → meldet zurück → nächste Schätzung kennt das Ergebnis |
| K02 Ressourcen | Konten, Guthaben (certain), Kontingente, Modelle, Datenalter, kein Schlüssel | Resources-Test inkl. „Schlüssel nie in der Antwort“ |
| K03 Kompetenzabgleich | veröffentlichte Fähigkeiten, Kontext, Lebenszyklus; Unbekanntes getrennt | Treffer nur mit voller Abdeckung; **Gegenprobe:** unbekannte Fähigkeiten als Treffer → Test schlägt an |
| K04 Wirtschaftlichkeit | Plankosten (estimated), Erfahrung mit Stichprobe, Verfügbarkeit, nur eine Ordnung (`by_planned_cost`) | keine erfundene Qualitätszahl (`quality_basis: unknown`), Unbekannte zuletzt, erschöpftes Kontingent = nicht verfügbar |
| K05 Team | Summe bekannter Kosten, Unbekannte gezählt, `fits_budget` nur wenn eindeutig, Parallelitätsgrenze aus den Tarifdaten | Parallelität 3 > 2 erkannt; unbekannt/ohne Budget → `null` |
| K06 Laufzeit | Signale + günstigere Alternativen mit gleichen veröffentlichten Fähigkeiten | Warnmodus stoppt nie; harte Sperre erscheint als `owner_hard_stop` |
| K07 Rückmeldung | idempotent je `evidence_ref`, gemessene/abgeleitete/unbekannte Kosten | doppelte Meldung = ein Ereignis; **Gegenprobe:** ohne Idempotenz schlagen zwei Tests an; unbekannte Kosten nicht als 0 gemittelt |
| K08 Abnahme | diese Tests + Vertrag + Übergabehinweise | s. u. |

## Nicht erfüllt / offen
1. **KiraBridge-/KirOS-Seite fehlt:** niemand ruft die Routen auf, niemand sendet K07-Meldungen (Übergabe im Vertrag beschrieben). Das Zusammenspiel KirOS/TollGate ist deshalb **nur auf der TollGate-Seite getestet**, nicht Ende-zu-Ende mit KirOS.
2. Kein eigener Qualitätswert: „Qualität“ ist ausschließlich die gemessene Erfolgsquote; bei wenigen Aufgaben hoch unsicher (Stichprobe wird mitgeliefert, keine Signifikanzbewertung).
3. Bearbeitungsdauer nur aus gemeldeten Werten erfolgreicher Aufgaben; keine Vorhersage.
4. Plankosten nutzen Listenpreise (Variante Basis) und die geplante Tokenzahl vom Aufrufer; Zeit-/Bild-Einheiten über `profile` nicht abgedeckt.
5. Alternativen vergleichen nur Preis, nicht Qualität; Anzeige in der Oberfläche fehlt.

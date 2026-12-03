# T07/T08 – Arbeitsbereich „Kosten & Anbieter“ und Auswertungen

Seite `GET /workspace` (eigenständig; `?embed=1` für die Einbettung im KiraBridge-Fenster: ohne Produktkopf, `frame-ancestors 'none'` wie beim Dashboard), vom Dashboard aus verlinkt. Statisch ausgeliefert (kein Build, keine neue Bibliothek), Texte DE/EN, Produktfarbe TollGate (`#e77745`), gemeinsame Gestaltungsbasis `networkpunkt.css` und der **gemeinsame Produktkopf mit den Tool-Icons** (`networkpunkt-product-header.js`, wie im Dashboard).

## Fensterstruktur (wie im KiraBridge-Fenster, `KiraBridge/docs/UI-SCHEMA.md`)
| Bereich | Umsetzung |
|---|---|
| Kopf | gemeinsamer Produktkopf mit Tool-Icons; Familienwechsel über dieselbe Host-Brücke wie das Dashboard |
| Titelzeile | unabhängige Schalter für linke/rechte Seitenleiste (`aria-pressed`), Titel, DE/EN, Einstellungen (Ansicht zurücksetzen, Zugangsschlüssel) |
| Links | Anbieter → Konten, Abos, Modelle (Suche); Auswahl steuert Mitte und rechts |
| Mitte | Registerkarten **Kosten · Verbrauch · Budget · Vergleich** in Produktfarbe, mit **K1–K4-Kennzeichnung** (Alt+1…4, Pfeiltasten) |
| Rechts | Kontext: Tarifpreise, Restguthaben (mit Sicherheitsvermerk), Limits mit Fenster/Reset |
| Statusleiste | Stand/Alter der lokalen Kopie, Fehler/Offline-Hinweis, Zähler, „Jetzt abgleichen“ |
Seitenleisten **unabhängig einklappbar, per Maus (Teiler ziehen, Doppelklick = Standard) und Tastatur (←/→, Umschalt = größer, Pos1/Ende) in der Breite verstellbar (180–520 px)**, Einstellungen (Breiten, Sichtbarkeit, Registerkarte, Auswahl, Zeitraum) **bleiben erhalten** (`localStorage`, defekte/blockierte Ablage → Standardwerte). Schmale Fenster: Seitenleisten werden Überlagerungen, geöffnet über dieselben Schalter, ohne horizontales Scrollen.

## Inhalte
Alles über die vorhandenen `/v1`-Routen (Consumer-Schlüssel aus demselben Browser-Speicher wie das Dashboard). **Güte-Kennzeichen sind Text, nicht nur Farbe:** gemessen/berechnet/beobachtet/geschätzt/unbekannt; feste, geschätzte und unbekannte Beträge stehen in getrennten Spalten, unbekannte Kosten mit „mindestens …“-Untergrenze, nie als 0. Alle Daten werden per `textContent` eingesetzt (kein `innerHTML` aus Daten).

## T08 Auswertungen (`accounting/reports.py`, `/v1/accounting/report/{history|per-task|providers}`)
- **Kostenhistorie** je Tag/Monat und Anbieter (fest | geschätzt | unbekannt getrennt, Ereigniszahl).
- **Anbietervergleich:** tatsächliche feste Ausgaben neben Listenpreis-Spanne aus der Tarifkopie.
- **Tatsächliche Kosten pro erfolgreich erledigter Aufgabe:** Aufgaben nach `task_id`, letzter gemeldeter Ausgang entscheidet; Kosten je Erfolg = **alle festen Ausgaben der entschiedenen Aufgaben (fehlgeschlagene Versuche eingeschlossen) ÷ erfolgreiche Aufgaben**; offene Aufgaben werden gezählt, nicht verrechnet; Aufgaben mit unbekannten/geschätzten Kosten werden **nicht** gemittelt (eigener Zähler, nie als 0), Stichprobengröße wird mitgeliefert.

## Tests
`tests/test_workspace_ui.py` (7): Fensterstruktur (Landmarken, Rollen, Teiler mit ARIA, vier Tabs mit K-Kennzeichen, Statusleiste, Schalter), keine ungesetzten Platzhalter/kein `innerHTML`, DE/EN vollständig, eingebettete Variante, Route inkl. Cookie/Frame-Schutz, **reine UI-Logik per Node** (Layout-Zustand normalisiert/begrenzt/übersteht Müll und gesperrte Ablage, Größenänderung, Tab-Umlauf, Geldformat „unbekannt“, Alter, Güte-Text). `tests/test_workspace_browser.py` (**echter Chrome headless per DevTools-Protokoll, kein Fenster**, opt-in `TOLLGATE_BROWSER_TESTS=1`; Skript `scripts/workspace_browser_probe.mjs`): 9 Prüfungen – Standardbreiten und Produktkopf, Einklappen mit Platzgewinn, Persistenz über Neuladen, Tastatur-Größenänderung mit Begrenzung und Speicherung, Alt+3, Kontextbereich für Konto, schmale Ansicht inkl. Überlagerung, defekte Ablage, kein `innerHTML`. **Gegenprobe:** ohne die expliziten Grid-Zellen (ausgeblendete Leiste verschob die Mitte auf 24 px Breite – im Browser gefunden, nicht durch Struktur-Tests) schlägt die Browserprobe an. Berichte (`tests/test_accounting.py`): Kosten je Erfolg inkl. fehlgeschlagener Versuche, Schätzung nie in festen Zahlen, Perioden, Anbietervergleich, Routen.

## Offen / Abgleich
- **„K-Kennzeichnungen“** (Plan T07) als K1–K4-Marker mit Alt-Tastenkürzeln umgesetzt; die Bedeutung ist im Plan nicht ausgeführt – bei abweichender Absicht anpassen.
- **Abgleich mit der laufenden KiraBridge-UI:** dort ist die Fensterstruktur nativ (AppKit/WKWebView, `UI-SCHEMA.md`); hier ist sie als Web-Seite nachgebaut (gleiche Bereiche, Schalter, Persistenz je Seitenleiste). Die gemeinsamen **Komponenten** (AppKit-Kopf, Titelleisten-Schalter) können nicht direkt wiederverwendet werden; die eingebettete Variante lässt den nativen Kopf stehen. Kein Eingriff in KiraBridge.
- Keine Diagramme (nur Tabellen/Balken); Einstellungen sind lokal je Browser-Speicher, nicht serverseitig.
- Erfassung der Nutzung speist sich bisher über `POST /v1/accounting/usage` (T04): ohne Daten zeigen die Tabellen „Keine Daten“.

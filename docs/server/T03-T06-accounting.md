# T03–T06 – Anbieter, Verbrauch, Kosten, Budget (`tollgate.accounting`, additiv zur bestehenden Fassade `usage_ledger`)

Eigene **persönliche** Datei `<TOLLGATE_HOME>/User/accounting.db` (SQLite WAL, 0600, nie synchronisiert, getrennt von der öffentlichen Tarifdatenbank). Tarifdaten kommen aus der lokalen Kopie (T01/T02).

## T03 Providerverwaltung (`accounts.py`)
Konto = Anbieter + Zugangsart (`api|cli|subscription`) + optional Abo-Tarif + **Zugangs-Referenz** (`env:NAME`, `4allpass:ID`, `keyfile:NAME`). Schlüsselwerte werden **abgelehnt** (nur Referenzen erlaubt), nichts davon steht in der Datenbank. Anbieter/Tarif werden gegen die lokale Tarifkopie geprüft (ohne Kopie: nicht prüfbar, erlaubt). `list_accounts` zeigt je Konto Modellzahl, Tarif und **Schlüssel-Vorhandensein** (`env`: ja/nein; `4allpass`/`keyfile`: *unbekannt* – nur der Eigentümer kann es sagen). Konten mit Verlauf werden deaktiviert statt gelöscht.

## T05 Kostenberechnung (`costing.py`)
Je Komponente Menge × Preis der passenden Einheit: Token (token/1k/1M), Zeit (Sekunde/Video-Sekunde/Minute/Stunde), Bild, Anfrage, Suche (1k) – Umrechnung nur innerhalb einer Familie. **Nicht umrechenbar → unbekannt:** `character` (in den Quellen mehrdeutig), `credit`, `month`, Fremdwährung, fehlender/unbekannter Preis, **angeforderte Variante ohne Preis (kein stiller Rückfall)**, falsche Einheit. Ein Teil unbekannt ⇒ **Summe unbekannt** (`NULL`), die bekannte Untergrenze steht separat (`cost_floor`). Güte: `measured` (vom Anbieter gemeldete Kosten), `derived` (gemessene/beobachtete Nutzung × Listenpreis), `estimated` (geschätzte Nutzung), `unknown`. **Güten werden nie zusammengerechnet.** Abo-Konten: 0 Grenzkosten (`derived`, zählt für Kontingente).

## T04 Verbrauch, Restguthaben, Kontingente (`usage.py`)
Ereignisspeicher `usage_event` (nur anhängen; Ergebnis `success|failure` einmalig nachtragbar → T08/K07; NULL-Kosten nur mit Güte `unknown`). `credit_remaining`: letzter Stand (gemessen/beobachtet/unbekannt) minus **nur feste** Ausgaben seitdem; geschätzte und unbekannte Ausgaben werden **nicht** abgezogen, sondern als Untergrenze/Zähler ausgewiesen (`certain=false`). `quota_view`: veröffentlichte Limits der Tarifdaten (Anfragen/Token) mit **gemessener** Nutzung im gleitenden Fenster (ISO-Dauer); Kalender-/unbekannte Fenster bleiben `unknown` (nicht geraten), schätzungsbehaftete Ereignisse machen das Ergebnis `certain=false`.

## T06 Budgetkontrolle (`budget.py`)
Richtlinien je Bereich (`global|provider|account|project`) und Fenster (Tag/Monat): Grenze, Warnschwelle (Standard 80 %), Modus `warn` (Standard) oder `hard`. **Eine Sperre gibt es nur, wenn der Eigentümer `hard` gesetzt hat** (Projektregel „keine Bremsen“); `warn` meldet nur. Ausgaben getrennt: fest / geschätzt / Ereignisse mit unbekannten Kosten (+ deren Untergrenze); Bewertung nimmt „mindestens bekannt“, unbekannte Kosten werden sichtbar gezählt, nie als 0 verschwiegen. Alarme einmal je Richtlinie/Periode/Stufe. `check()` ist **Rat an den Aufrufer**; die atomare Reservierung für parallele Agenten bleibt `workflow_control` (Quote aus dem Preisdienst, A06) – Zusammenspiel wird in G03 getestet.

## Schnittstellen (`/v1/accounting/…`, Consumer-Authentisierung; Schreiben von Konten/Richtlinien nur admin)
`GET|POST accounts`, `POST usage`, `GET credit/{account}`, `GET quota/{provider}`, `GET budget`, `POST budget/policies`, `GET budget/check`.

## Tests (`tests/test_accounting.py`, 25)
Referenzen statt Schlüssel (mit Kontrollprobe: der Wert liegt in der Umgebung, nicht in der DB), Kosten gegen **unabhängige Rechnung für jede Abrechnungseinheit** (9 Fälle inkl. Minute/Sekunde, Bild, Anfrage, Suche, Video), unbekannt/unsupported/Variante/Einheit, Güte-Übertragung, Abo, nur anhängen, Restguthaben mit Unsicherheit, Kontingente, Richtlinien (Schwellen, Hard nur wenn gesetzt, Bereiche, Periodenwechsel, Alarme einmal), HTTP-Ende-zu-Ende. **Gegenproben:** `warn` darf nicht stoppen; geschätzte Ausgaben nicht in der festen Zahl; Variante nicht ignorieren – jeweils schlägt ein Test an.

## Offen
- `character`-Einheit der Quellen ist mehrdeutig (pro Zeichen/1k/1M) → unbekannt, bis die Daten eindeutig sind (Schema v1.1).
- `accounting/ingest.py` bucht `agent_events`-Nutzungsereignisse (Anbieter/Modell/Konto liefert der Aufrufer) – ohne Eingriff in das Journal. Die Erfassung ist **nicht** in den bestehenden Admit-/Invoke-Pfad verdrahtet (kein Eingriff in den Kern ohne Abgleich); Einspeisung kommt über `POST /v1/accounting/usage` und später `agent_events`.
- Guthaben-/Verbrauchsabfragen der Anbieter (Adapter `read_usage`, A02) sind nicht angebunden; Stände werden bisher manuell/`observed` eingetragen.
- Abo-Fenster mit Kalenderlogik (`P1M`, `calendar`) und Reset-Zeitpunkte sind nur als Text der Quelle verfügbar.

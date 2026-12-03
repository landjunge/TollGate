# A03 – Update-System / Hausmeister (Entwurf, Stand 2026-12-03)

Grundlage: R05/R07 (Rohabruf, Hash, Zweitquelle), A01 (Revisionen, `source_fetch`), A02 (`price_source` im Adapter), Plan 78 (U01–U08: **kein dauerhaft laufender KI-Agent**). Artefakte: `provider-db-v1-ops.sql`, `hausmeister_prototype.py` (getestet).

## Grundsatz
Der Hausmeister ist **deterministischer Code** (Zeitgeber + Abruf + Parser + Validierung), kein Agent. Läuft serverseitig per Zeitgeber (systemd-Timer/cron), Standard **täglich je Quelle**, je Provider anpassbar (`schedule.interval_s`); zusätzlich Auslöser `manual` und `start`. KI wird nur als **einmaliger, ausdrücklich gestarteter Prüfauftrag** für Seiten ohne Parser eingesetzt; ihr Ergebnis läuft durch dieselbe Validierung.

## Quellenklassen
| Klasse | Beispiele (aus R04) | Verhalten |
|---|---|---|
| **T1 maschinenlesbar** (API/JSON, deterministischer Extraktor) | OpenRouter Modell-API (im Test gegen Live-API 28/28 identisch), OpenCode Zen `/models`, genai-prices `data.json` als Gegenprüfung | automatisch übernehmen, wenn validiert und plausibel |
| **T2 Seite/Doku** (HTML, Changelog) | Anthropic/OpenAI/Google/DeepSeek-Preisseiten u. a. | nur Änderungserkennung per Hash/Diff → Ereignis `needs_review`; **keine** automatische Übernahme |
Ehrlicher Stand: heute ist nur OpenRouter als T1 belegt; alle anderen Anbieter beginnen als T2, bis je Anbieter ein Extraktor mit Test existiert (U01). Lizenz der LiteLLM-Preisdatei bleibt offen (R00), Nutzung nur als Gegenprüfung nach Klärung.

## Pipeline je Quelle (`run_source`)
1. **Abruf** (Rohbytes) → `content_sha256`, `prev_sha256` in `source_fetch` (Beweiskette, löst R05-Mangel 1).
2. Hash gleich → Lauf `unchanged`, keine Revision.
3. T2 → `needs_review` + Ereignis; T1 → **Extraktor** (Adapter `price_source`, A02).
4. **Validierung**: Schema v1, Dezimalpreise ≥ 0, nicht leer, Einheit/Währung bekannt. Fehler → `invalid`, Ereignis `problem`, **letzte gültige Daten bleiben**.
5. **Diff** gegen aktuelle Zeilen: neue Modelle → Ereignis `model_seen`; verschwundene Modelle → Ereignis `model_missing`, **nie automatisch geschlossen** (Abschaltung nur mit Beleg).
6. **Plausibilität**: Preisänderung > +300 % oder < −50 % → `held_change` (gültig, aber **nicht** übernommen) + Ereignis `anomaly`; Freigabe durch Bestätigung (U07) oder zweite Quelle. Das ist ein Datenqualitäts-Tor für Anbieterdaten, keine Drosselung von Schreibzugriffen.
7. **Übernahme**: alle akzeptierten Änderungen eines Laufs in **einer** Revision (A01: Zeile schließen + neue Zeile + `change_log` mit `fetch_id`), Ereignisse `change`.
8. **Ausfall**: Quelle nicht erreichbar → `unreachable`, `source_health.stale=1`, Zähler; Ereignis `info`, ab 3 Fehlschlägen `problem`; Daten bleiben, Alter sichtbar.

## Datenmodell (Addendum)
`schedule`, `source_health`, `update_run` (Auslöser, Ergebnis, Verweise), `held_change`, `update_event` (Stufen info/change/anomaly/problem, quittierbar) – TollGate zeigt sie an (U07), der Sync (A04) überträgt Ereignisse mit.

## Zuordnung Plan 78
U01 Quellen über Adapter → `price_source`/Extraktoren; U02 Zeitsteuerung → `schedule` + Timer; U03 Änderungen erkennen → Hash, Diff, `model_seen/missing`; U04 Validierung → Schritte 4+6; U05 Übernahme → Schritt 7; U06 Fehlerbehandlung → Schritt 8; U07 Anzeige → `update_event`; U08 Abnahme → Prototyp-Tests als Grundlage.

## Test (`python3 docs/architecture/hausmeister_prototype.py`, kein Netzwerk)
Acht Fälle gegen die echte A01-Datenbank (13 Anbieter): gleicher Inhalt → `unchanged`; +50 % → `applied` (1 neue Revision); ×20 → `held`, aktueller Wert bleibt (0.5) ; negativer Preis → `invalid`, nichts übernommen; Quelle 503 → `unreachable`, `stale=1`; Seite ohne Extraktor → `needs_review`; entferntes Modell → nur Ereignis. Genau 2 Revisionen (Import + 1 Änderung), alle Prüfungen bestanden. Zwei Testfehler während der Entwicklung (veraltete Spiegelung der Quelle, falsche Haltewert-Prüfung) wurden im Test korrigiert, nicht im Verhalten.

## Nachtrag (A04)
Der Diff vergleicht je **Variante** (`price.variant`, A01-Nachtrag): ein Extraktor verwaltet nur die Zeilen mit seiner Variante (Basis `''`). Vorher waren Preisvarianten vermischt worden; der Test hatte es nicht gezeigt (OpenRouter hat nur Basispreise). Alle acht Testfälle laufen weiter.

## Offen
- Extraktoren je Anbieter (U01); Priorität: OpenRouter, OpenCode Zen, MiniMax, DeepSeek.
- Schwellen 300 %/−50 % sind Startwerte; je Anbieter anpassbar zu machen.
- Wer gibt `held_change` frei (Rolle/Authentisierung): A05; Anzeige: A06.
- Rohinhalt-Archiv (Dateien neben DB) und Aufbewahrung: S06.

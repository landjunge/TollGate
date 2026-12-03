# U01–U06 – Hausmeister (`tollgate.hausmeister`)

Deterministisch, **kein dauerhaft laufender KI-Agent**: Timer startet `python -m tollgate.hausmeister due --data-dir DIR`, Ergebnis je Quelle steht in `update_run`, Befunde in `update_event` (werden per Sync und `/v1/events` ausgeliefert).

## U01 Quellen über Adapter
`SourceAdapter(provider_id, source_id, url, tier, kind, interval_s, extract)` – je Quelle eine kleine, einzeln austauschbare Einheit (`REGISTRY`, `register()`); **T1** maschinenlesbar mit reinem Extraktor `bytes → [Offer]`, **T2** Seite ohne Extraktor. `fetch_raw`: **Rohbytes** + Status + SHA-256 (keine Zusammenfassung → behebt R05-Mangel 1 für jede Quelle mit Adapter), nur https, Größen-/Zeitgrenze, neutraler User-Agent. Erster Adapter: OpenRouter `/api/v1/models` (input, output, cache_read, cache_write, cache_write_1h als Variante; `-1` = dynamischer Preis wird übersprungen).
**Live (2026-12-03):** 909 KB Antwort, 468 Modelle; Lauf gegen eine Kopie des Datensatzes: 445 neue Modelle + 4 ergänzte Preise, **0 geänderte Preise** (Datensatz stimmt mit der Quelle überein), 0 fehlend; zweiter Lauf `unchanged` (Hash-Kette).

## U02 Zeitsteuerung
`schedule` je Quelle (Standard täglich, `interval_s` je Anbieter änderbar, `enabled`); `run_due` führt nur fällige Quellen aus; manueller Auslöser `run --provider --source` ignoriert den Plan; `sources` zeigt Plan und Gesundheit.

## U03 Änderungen erkennen
Hash gleich → `unchanged` (kein Extrahieren). Sonst Vergleich je (Modell, Komponente, Variante): geänderter Preis, **neues Modell** (Modell + Preise in derselben Revision), neue Komponente/Variante, **fehlendes Modell** (Ereignis `model_missing`, wird **nie automatisch geschlossen**). T2: erster Abruf `baseline`, danach `needs_review` mit Ereignis `page_changed`, keine Übernahme.

## U04 Validierung
Leere Extraktion, doppelte/fehlende Modell-IDs, nicht-dezimale oder negative Preise → `invalid`, Daten bleiben (Ereignis `problem`). Plausibilität: Preis > +300 % oder < −50 %, **0 → bezahlt** → `held_change` (nicht übernommen, Ereignis `anomaly`); identische offene Vorschläge lösen den Alarm nicht erneut aus. Freigabe über API/Operator (S04/S05).

## U05 Versionierte Übernahme
Ein Lauf = höchstens **eine** Revision (`open_revision`, Absturz mittendrin → nichts übernommen); jede Änderung mit `fetch_id` im `change_log` (Beleg: Hash des Rohabrufs); Verlauf per `price_as_of`.

## U06 Fehlerbehandlung
Quelle nicht erreichbar: letzte gültige Daten bleiben, `source_health.stale=1`, `consecutive_failures` zählt, Ereignisstufe `info` → ab 3 Fehlern `problem`; erfolgreicher Lauf setzt zurück.

## Tests (`tests/test_hausmeister.py`, 18, ohne Netz; Fixture `tests/fixtures/openrouter_models_sample.json` aus der echten Antwort)
Extraktor (Komponenten/Varianten/−1), Erstlauf in einer Revision ohne Schließen fehlender Modelle, unveränderter Inhalt = keine Revision + Hash-Kette, plausible Änderung mit Verlauf und Beleg, **unplausibel gehalten** (nicht wiederholt gemeldet) und durch Operator freigebbar, 0→bezahlt gehalten, vier Fälle ungültiger Quelldaten, Ausfall→stale→Eskalation→Erholung, T2-Seite, **Austausch eines Adapters ohne Änderung am Kern**, Zeitplan/manuell/deaktiviert, `fetch_raw` (http abgelehnt, zu groß, Hash), **kein halb übernommener Lauf**, CLI. **Gegenprobe:** ohne Plausibilitäts-Tor schlagen drei Tests an.

## Offen
- Nur **ein** T1-Adapter (OpenRouter); alle übrigen Anbieter sind T2/ohne Adapter. Weitere Quellen (z. B. LiteLLM-Preisdatei: Lizenz offen, R00) brauchen je einen Adapter; Seitenquellen bleiben ohne Extraktor Handarbeit mit Hash-Hinweis.
- Neue Modelle erhalten nur Preise (keine Fähigkeiten/Limits) – Ergänzung durch Review.
- U07 Anzeige in TollGate: Server liefert Ereignisse (`/v1/events`, Sync); die Darstellung in der TollGate-Oberfläche folgt in T07.

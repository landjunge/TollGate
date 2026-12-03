# U08 – Abnahme Hausmeister (Stand 2026-12-03)

**Betrieb:** Benutzer-Timer `tollgate-hausmeister.timer` auf dem vServer, täglich 02:30 (± 10 min, nachholend), vor der Sicherung um 03:30; Dienst `tollgate-hausmeister.service` = `python -m tollgate.hausmeister due`. Erster echter Lauf gegen die Produktionsdatenbank am 2026-12-03 (vorher Sicherung): OpenRouter 468 Modelle, 445 neue Modelle + 4 ergänzte Preise in **einer** Revision, 0 geänderte Preise; danach `unchanged`. Produktion: 460 OpenRouter-Modelle, Revision 2.

**Abnahmeskript** `scripts/hausmeister_acceptance.py` (auf dem Server, **16/16 PASS**; Produktion nur gelesen, Fehlerfälle auf einer Kopie mit der **echten** Antwort als Futter):
Verlauf: Revisionen lückenlos, jede Hausmeister-Revision mit `change_log`, jede geschlossene Preiszeile hat einen Nachfolger; Produktion: letzter Lauf erfolgreich, jeder Hausmeister-Abruf mit SHA-256, Quelle nicht veraltet, keine geschätzten Daten; Live-Abruf liefert Hash + > 100 Modelle; Fälle: identisch → `unchanged` ohne Revision; +50 % übernommen mit Verlauf; ×40 gehalten ohne Revision und Preis unverändert; Müll-Preis und leere Quelle → `invalid`, Daten bleiben; Quelle 3× aus → Daten bleiben, `stale`, Eskalation info→info→problem; Erholung löscht `stale`; verschwundenes Modell → gemeldet, **nicht** geschlossen.

**Tests:** `tests/test_hausmeister.py` (18) in CI 3.11/3.12 grün.

## Nicht erfüllt / offen
1. **Nur eine Quelle automatisiert** (OpenRouter). Die übrigen 12 Anbieter haben keinen Adapter; ihre Quellen sind Seiten (T2) ohne Rohabruf-Hash in der Datenbank – R05-Mangel 1 bleibt für sie bestehen, bis je Anbieter ein Adapter/Abruf eingerichtet ist (eigene Arbeit je Anbieter; LiteLLM-Preisdatei: Lizenz offen).
2. **U07 Anzeige:** der Server liefert Ereignisse (API, Sync); die Darstellung in der TollGate-Oberfläche folgt in T07. Der Erstlauf erzeugt 445 `model_added`-Ereignisse (laut, aber ehrlich) – die Anzeige braucht Gruppierung/Quittierung.
3. Neue Modelle haben nur Preise (keine Fähigkeiten, Limits, Lebenszyklus).
4. Kein Test gegen echte Preisänderungen im Feld (bisher 0 Änderungen beobachtet); Plausibilitätsgrenzen sind Annahmen aus A03.

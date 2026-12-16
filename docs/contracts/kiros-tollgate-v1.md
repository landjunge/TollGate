# Vertrag `tollgate.kiros.v1` – KirOS ↔ TollGate

**Zuständigkeit (Plan Eintrag 80):** TollGate liefert Kosten- und Ressourceninformationen und nimmt Ergebnisse entgegen. **KirOS trifft die Einsatzentscheidung.** Nichts in diesem Vertrag wählt, weist zu oder blockiert; Ausnahme ist allein eine vom Eigentümer gesetzte harte Budgetgrenze, die als Signal `owner_hard_stop` erscheint (die Prüfung des Budgets bleibt in KiraBridge, `kiros_api`).

**Transport:** HTTP auf dem lokalen TollGate (`/v1/kiros/…`), Authentisierung wie alle `/v1`-Routen (Consumer-Schlüssel, z. B. ein eigener Consumer `kiros`). Alle Antworten tragen `"contract": "tollgate.kiros.v1"`; neue Felder dürfen hinzukommen, bestehende ändern nur mit neuer Version.

**Grundregeln (gelten in jedem Feld):** `null` = unbekannt, **nie 0 und nie geschätzt**; Güte steht dabei (`measured`/`derived`/`estimated`/`unknown`), Gewissheit als `certain`; Fähigkeiten sind *veröffentlichte Angaben*, keine gemessene Qualität; Erfahrungswerte tragen ihre Stichprobengröße.

| K | Route | Zweck |
|---|---|---|
| K02 | `GET /v1/kiros/resources` | aktive Konten mit Zugangs-Vorhandensein (`true/false/null`, nie der Schlüssel), Restguthaben (mit `certain`), Kontingente (Grenze/verbraucht/Rest/Reset-Text), verfügbare Modelle, Anbieter ohne Konto, Alter der Tarifkopie |
| K03 | `GET /v1/kiros/capabilities?need=text,tools&provider=&min_context=` | Modelle, deren *veröffentlichte* Fähigkeiten `need` abdecken; **unbekannte Fähigkeiten getrennt** (`unknown_capabilities`), nie als Treffer; Kontext, Lebenszyklus (`retire_on`, `successor`) |
| K04 | `POST /v1/kiros/estimate` `{candidates:[{provider,model}], profile:{tokens_in,tokens_out,…}}` | je Kandidat: geplante Kosten (Listenpreis × geplante Token, Güte `estimated`, unbekannt = `null` mit Untergrenze), Erfahrung (Aufgaben, Erfolgsquote, Kosten je Erfolg, Dauer, Stichprobe), Verfügbarkeit (`ok`/`no_account`/`quota_exhausted`), `by_planned_cost` (einzige Ordnung, die TollGate berechnen kann; Unbekannte zuletzt) |
| K05 | `POST /v1/kiros/team` `{members:[{role,provider,model,tokens_in,tokens_out}], budget_microusd}` | Summe bekannter Plankosten, Anzahl Mitglieder mit unbekannten Kosten, `fits_budget` (`null`, wenn etwas unbekannt oder kein Budget genannt), Probleme (`concurrency_limit_exceeded` aus den Tarifdaten, fehlende Konten, erschöpfte Kontingente) |
| K06 | `POST /v1/kiros/runtime` `{provider,model,account,project,profile}` | Signale: `budget_warn`, `budget_exceeded`, `owner_hard_stop`, `quota_low:…`, `credit_low`, `provider_data_stale`; Budgetstand; Alternativen mit **gleichen veröffentlichten Fähigkeiten**, günstigeren Plankosten und verfügbarem Konto (Information, kein Befehl) |
| K07 | `POST /v1/kiros/outcome` `{task_id,provider,model,success,evidence_ref,work_id?,duration_ms?,tokens_in?,tokens_out?,reported_microusd?,account?,project?,agent?}` | Rückmeldung eines abgeschlossenen Auftrags. **Idempotent je `evidence_ref`** (gleicher Beleg + gleiches Ergebnis → `duplicate:true`; anderes Ergebnis → 422). Kosten: gemeldet (`measured`), aus Token × Preis (`derived`) oder **unbekannt**, wenn nichts gemessen wurde (dann nicht in Durchschnitte einbezogen). Verbessert die Erfahrungswerte in K04 |

## K07 – optionale Herkunft

`work_id` bezeichnet den KiraBridge-Auftrag. `task_id` bleibt die lokale Aufgabe. Jeder tatsächlich abgerechnete Versuch hat seinen eigenen stabilen Beleg `evidence_ref`. Die Buchung erhält die lokale `event_id`. Mehrere Belege können zum selben Auftrag gehören. Ausschließlich `evidence_ref` bestimmt die Deduplizierung. Ein abweichendes Ergebnis bleibt ein Fehler (422).

- Ohne `work_id` oder bei `null` bleibt die bisherige Antwort unverändert. Andere Werte müssen vollständig auf `tw-[0-9a-f]{32}` passen (sonst 422).
- Beim ersten Beleg werden Buchung und optionale Herkunft atomar gespeichert. Die Antwort bestätigt eine angegebene `work_id` auch bei identischer Wiederholung.
- Bei gleicher `evidence_ref` und gleichem Ergebnis bleibt `duplicate: true` mit der ursprünglichen `event_id` erhalten. Weicht die angegebene ID ab, enthält die Antwort `work_id_status: conflict`. Fehlt die ursprüngliche Zuordnung, gilt `work_id_status: unbound`. Beide Antworten lassen die ID aus. Keine Nachtragung oder Änderung am Originalbeleg.
- Die Herkunft ist eine Angabe des Meldenden. TollGate prüft damit weder einen Auftrag noch eine Berechtigung und löst keine Aktion aus.

## Übergabe an KiraBridge/KirOS (nicht von TollGate umgesetzt)
- KirOS erreicht TollGate heute nicht direkt: `kiros_api` ist die schmale Fassade und nennt die TollGate-Budgetprüfung ausdrücklich als KiraBridge-Sache. Vorschlag (eigener Abgleich nötig, keine Änderung ohne die laufende Entwicklung zu prüfen): eine Funktion/MCP-Aufgabe in der Fassade, die diese sechs Routen mit dem Consumer-Schlüssel der Familie aufruft; der Consumer braucht für K07 Schreibrecht nur auf `/v1/kiros/outcome`.
- Die Rückmeldung (K07) sollte KirOS/KiraBridge beim Abschluss eines Auftrags senden, mit stabilem `evidence_ref` (z. B. Team-/Task-ID + Versuchszähler), damit Wiederholungen nach Verbindungsstörungen keine Doppelzählung erzeugen.
- Verbindliche Eigenschaften, auf die sich KirOS verlassen kann: Antworten sind ohne Netzwerk verfügbar (lokale Kopie), ein veralteter Stand blockiert nie (`provider_data_stale` ist nur ein Signal).

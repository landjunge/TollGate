# A06 – Integration (Kostenberechnung, Budgetkontrolle, KirOS)

Grundlage: B05 (Schnittstellen-Ist), A01–A05. Artefakt: `integration_prototype.py` (11 Prüfungen, nutzt das **echte** `tollgate.workflow_control`, kein Netzwerk). Keine Änderung an KiraBridge/KirOS/4AllPass; Abgleich mit deren Entwicklung vor jeder Umsetzung (K-Aufgaben).

## Leitlinie
`workflow_control` bleibt **der** Budgetvertrag (reserve → dispatch → settle → stop, Micro-USD als ganze Zahl, `bounded`/`stop_only`). Die Preisdatenbank liefert nur **Zahlen und Vorschläge**, sie erteilt nie selbst eine Freigabe. Zwischen beiden steht ein kleiner, rein lesender **Preisdienst** auf dem Client (liest die lokale Kopie aus A04, offline lauffähig).

```
Server-DB ──Sync(A04)──► lokale Kopie ──► Preisdienst ─┬─ cost_bound   ─► Quote-Vorschlag ─► (vertraute Registrierung, A05 admin) ─► workflow_control.reserve/settle
                                                       ├─ compare      ─► KirOS/KiraBridge (nur lesen)
                                                       └─ quota_view   ─► Plan-/Kontingentanzeige
```

## Preisdienst (Funktionen)
| Funktion | Ergebnis | Regeln |
|---|---|---|
| `cost_bound(provider, model, tokens_in, tokens_out, cache_read, cache_write)` | `{status, max_microusd, basis, missing}` | Obergrenze, aufgerundet auf ganze Micro-USD, Dezimalrechnung. **Unbekannter Preis, Währung ≠ USD oder nicht unterstützte Einheit → `status: unknown`, kein Wert, keine Schätzung.** Bei mehreren offenen Varianten zählt die teuerste. `basis` nennt Revision und Preiszeilen. |
| `propose_quote(...)` | Quote-Vorschlag oder `None` | `None`, sobald ein Preis unbekannt ist → `workflow_control` bleibt bei `UNBOUNDED_COST`. Ein Vorschlag ist **keine** Quote: erst die vertraute Registrierung (admin, A05) macht daraus `Quote`. |
| `compare(kandidaten, Umfang, verbleibend)` | Liste je Kandidat | Billigste zuerst, **Unbekannte zuletzt und sichtbar** (nie ausgeblendet oder geraten); Restkontingent wird nur durchgereicht, wenn gemessen/bekannt. |
| `settle`-Betrag | gemessene Nutzung × Preis | Abrechnung nur mit gemessener Nutzung (`extract_usage`, A02) und Beleg (`evidence_ref`); geschätzte/unbekannte Nutzung rechnet nie ab (Vertrag `agent_events`). |

## Budgetkontrolle und parallele Agenten
- Töpfe, Atomarität, Idempotenz, Stop-Barriere, Überschreitung = Incident + Sperre: **unverändert** aus `workflow_control` (Bestandstests). Im Prototyp bestätigt: 8 Threads gegen Platz für 2 Reservierungen → genau 2 `RESERVED`, 6 `DENIED`; Abrechnung unter der Reservierung gibt den Rest frei; Abrechnung über der Grenze sperrt den Topf (`ACCOUNTING_MISMATCH`).
- Bestehende `stop_only`-Aufträge bleiben unberührt (Modus-Konflikt wird weiter erzwungen).
- **Lücke (aus B05-3):** gemeinsame Anbieter-/Abo-Kontingente (Fenster) sind nicht Teil von `reserve`. Vorschlag: eigene clientseitige `quota_reservation` (nur Anzeige und Vorab-Warnung, **keine** Ablehnung ohne Auftrag des Betreibers) – Umsetzung T-Aufgaben, Abgleich mit KiraBridge.

## KirOS / KiraBridge
- Bleibt wie heute: Budgetprüfung in KiraBridge (`kiros_api`), KirOS dünnes Frontend. TollGate liefert nur **lesende** Endpunkte (neu, K-Aufgaben): `GET /v1/prices/compare`, `GET /v1/prices/bound`, `GET /v1/quota` – gleiche Consumer-Authentisierung wie `/v1/*` (Rolle `reader` genügt).
- Ergebnisrückmeldung (Kosten pro erfolgreicher Aufgabe): optionales Feld `outcome` in `agent_events` (B05-6) – Vertrag mit KiraBridge abstimmen, rückwärtskompatibel.
- Adaptersicht: Adapter v2 `propose_quote` speist den Preisdienst; die Registrierung bleibt vertraut.

## 4AllPass
Unverändert: `TollGateDispatch` nutzt `reserve`+`dispatch`. Die synthetische Null-Quote wird erst ersetzt, wenn ein bezahlter Adapter mit durchsetzbarer Obergrenze registriert ist; Schlüssel bleiben im geschützten Executor (A05).

## Befunde aus dem Prototyp
1. **ID-Zeichensatz:** `workflow_control` erlaubt in `adapter_id`, `target_id`, `price_basis` nur `[A-Za-z0-9_.:-]` (≤128). Modell-IDs wie `anthropic/…` (OpenRouter) sind ungültig → `target_id` braucht eine eindeutige Abbildung (`slug`); `price_basis` darf kein Komma enthalten. Abbildung muss in der Registrierung kollisionsfrei geprüft werden (offen: Kollisionsprüfung).
2. **Abdeckung:** Alle 82 Modelle des Datensatzes mit Input-/Output-Preis sind mit `cost_bound` bezifferbar (alle Token-Einheiten, USD). Der Datensatz enthält aber keine unbekannten Token-Preise; der Unbekannt-Pfad wurde an einer Kopie mit entferntem Preis geprüft. OpenRouter ist mit 14 Modellen nur eine Stichprobe → Vollimport in S03.
3. **Nicht token-basierte Einheiten** (Minute, Bild, Zeichen, Suchanfrage): derzeit `unknown` (bewusst, keine Umrechnung); Schema v1.1 und Preisdienst brauchen dafür je Einheit eine Berechnungsregel (Nutzungsmaß vom Adapter).
4. **Teuerste Variante als Obergrenze** kann das Budget deutlich überschätzen (z. B. Schnellmodus). Besser: Variante im Auftrag wählen (Adapter kennt sie) – Feld `variant` ist in der DB vorhanden (A01).
5. Aufgabentest: ein erster Testlauf hing (offene Transaktion beim `backup`); behoben mit `commit()` und kein Fehler im Produktcode. Test 2 prüfte zunächst leer (Datensatz hat keinen unbekannten Token-Preis) und wurde auf eine Kopie mit entferntem Preis umgestellt.

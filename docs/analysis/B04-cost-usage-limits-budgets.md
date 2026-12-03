# B04 – Kosten-/Verbrauchserfassung, Limits und Budgetfunktionen (origin/main a98b2ea, Stand 2026-12-03)

## Ablauf eines Aufrufs (Ist)
`gateway/admit.py` (fail-closed): Request-Klasse → `cost.check_cost_guard` (High-Risk, `max_usd_day` Provider/global) → `limits.check_limits` / `check_consumer_limits` (Aufrufe, Tokens, Zeichen, USD, Kurzfenster pro Minute/Stunde, Tool-Calls, Request-Größe) → Circuit → erlaubt. Vor dem HTTP-Aufruf `usage_ledger.try_reserve_day_call` (+1 Call atomar). Nach der Antwort `record_usage(...)` – aufgerufen nur aus `service.py` und `chat_stream.py`.

## Funktionen
- **Erfassung**: Tokens in/out, Zeichen, Calls, Fehler, Latenzen je Provider/Op/Consumer pro Tag (`usage_ledger`). Tokens aus Provider-Antwort (`usage` in OpenAI-kompatibler Antwort; Streaming mit `include_usage`).
- **Kosten**: `usd` entweder vom Aufrufer oder **geschätzt** aus Tokens × `distill`-Rate (ein Input-/Output-Paar) bzw. Fallback (0,25/0,75 USD je 1 Mio.). Kein Cache-/Reasoning-/Bild-/Audio-Pricing, keine Gültigkeitsdaten, kein Abgleich mit tatsächlicher Rechnung.
- **Limits** (`app_config`, je Provider und `consumer_envelopes`): `max_calls_day`, `max_tokens_day`, `max_usd_day`, `max_usd_hour`, `max_usd_request`, `max_requests_minute`, `max_tokens_request`, `max_tool_calls`, Scope-Prüfung je Consumer. Globales `cost_guard.max_usd_day_global`. High-Risk-Provider (z. B. google) erst nach ausdrücklichem `enabled`.
- **Schutz**: `protect/` (Raten, Freeze, free_policy, package_deny), `agent_guard` (Kurzfenster-Versuche), `agent_gate` (read-only: darf der Agent heute starten? Verweigert nur über Nutzer-`max_usd_day`; Plan-Erschöpfung wird gemeldet, nie verweigert), `suggest` (Konfigurationsvorschläge aus Ledgermustern, nie automatisch).
- **Plan-/Kontingentstatus** der Abo-CLIs: `plan_status` (codex/claude/grok) mit Fenstern; von `agent_gate` gelesen, nicht erzwungen (Stop-only-Verträge).
- **Workflow-Ebene**: `workflow_control` budgetiert je Actor mit `bounded`/`stop_only`; `workflow_guard`, `workflow_observations`.

## Befunde / Lücken
**Korrektur nach B05:** `workflow_control` reserviert bereits atomar USD (Micro-USD, Maximum der Quote), bucht per `settle` ab und gibt den Rest frei; die Lücke gilt für den allgemeinen Gateway-/Ledger-Pfad und für nicht angeschlossene Wege (siehe B05).
1. **Gateway-/Ledger-Pfad: Reservierung nur für Calls**, nicht für USD/Tokens; Kostenlimits prüfen den Stand *vor* dem Aufruf (Ledger-Summe + Schätzung) ohne Reservierung → bei N parallelen Agenten kann `max_usd_day`/`max_usd_request` gemeinsam überschritten werden (Check-then-act; Lock schützt nur den Zähler). Keine Abrechnung gegen Reservierung, keine Freigabe ungenutzter Reservierungen.
2. **Im Ledger wird unbekannter Verbrauch nicht modelliert** (`agent_events` und `workflow_control` trennen measured/observed/estimated/unknown, das Ledger nicht): fehlt `usage` in der Antwort, ist `usd` 0 oder geschätzt – ohne Kennzeichnung „unbekannt/geschätzt“ im Ledger (Plan 81 G03 fordert Tests für unbekannte Verbrauchsdaten).
3. **Preise fest und grob**: Kostenlogik kann Qwen/OpenAI/Anthropic-API/xAI nicht bepreisen (keine Distills), und die Recherchedaten (Komponenten, Stufen, Gültigkeit) werden nicht gelesen.
4. **Plan-Kontingente (Abos) und API-Budgets sind getrennte Welten**; Abo-Fenster werden nur gemeldet. KirOS-Modellwahl braucht eine einheitliche Sicht (Kosten pro Aufgabe, verbleibendes Kontingent, Reset).
5. **Keine Messung von Erfolg/Wiederholungen** → „Kosten pro erfolgreicher Aufgabe“ (Plan 71) nicht ableitbar; `operations.measured` im Datensatz bleibt leer, bis Erfassung ergänzt wird.
6. **Einziger Schreiber** der Verbrauchsdaten sind `service` und `chat_stream`: Aufrufe über andere Wege (agent_events, Plan-Snapshots, Drittclients) landen nicht im Ledger.
7. Stärken beibehalten: fail-closed, Append-Only-Audit, Stop-only-Vertrag, Vorschlagen statt Anwenden.

Quellen: `gateway/admit.py`, `limits.py`, `cost.py`, `usage_ledger.py`, `agent_gate.py`, `protect/`, `workflow_control.py`, `app_config.py` @ a98b2ea. Nächste: B05.

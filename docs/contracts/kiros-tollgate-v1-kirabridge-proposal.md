# Vorschlag für KiraBridge: Fassade zum Vertrag `tollgate.kiros.v1`

Stand 2026-12-03. **Vorschlag zur Prüfung durch die KiraBridge-Entwicklung; in KiraBridge wurde nichts geändert** (dort liegen fremde, uncommittete Änderungen im Arbeitsbaum). Vertrag: `kiros-tollgate-v1.md`.

## Ausgangslage
`kirabridge.kiros_api` ist die schmale, getestete Fassade für KirOS (`__all__`: `MCPClientPool`, `codex_verified_answer`, `load_bridge_config`, `local_peer`, `team_role_profiles`). Die TollGate-Budgetprüfung bleibt laut Fassadentext in KiraBridge. Neu wäre nur ein **lesender/meldender** Weg zu den sechs TollGate-Routen.

## Vorschlag (klein, additiv)
Neue Namen in `__all__` (Änderung braucht laut `docs/KIROS-API.md` einen Test aus KirOS-Sicht in `tests/test_kiros_api.py`):

```python
# kirabridge/tollgate_info.py  (nur stdlib, kein Anbieter-/Schlüssel-Baustein)
def tollgate_resources(config) -> dict          # GET  /v1/kiros/resources
def tollgate_capabilities(config, need, provider=None, min_context=None) -> dict
def tollgate_estimate(config, candidates, profile) -> dict
def tollgate_team(config, members, budget_microusd=None) -> dict
def tollgate_runtime(config, provider, model="", account="", project="", profile=None) -> dict
def tollgate_report_outcome(config, *, task_id, provider, model, success, evidence_ref, **measured) -> dict
```
- **Zugang:** TollGate-URL und Consumer-Schlüssel aus der bestehenden KiraBridge-Konfiguration (derselbe Weg wie die TollGate-Budgetprüfung/`configured_workflow` mit gepinnter Quelle); Schlüssel nur im Prozess, nie in Rückgaben/Logs.
- **Ausfall = geschlossene Antwort, kein Abbruch:** TollGate nicht erreichbar → `{"available": false, "reason": "..."}`; KirOS entscheidet ohne die Zusatzinformation weiter. Nie raten, nie blockieren (Projektregel).
- **Rückmeldung (K07):** beim Abschluss eines Team-Auftrags `tollgate_report_outcome` mit **stabilem `evidence_ref`** (z. B. `kirabridge:<team_id>:<task_id>:<attempt>`); Wiederholungen sind idempotent. Messwerte nur melden, wenn vorhanden (`tokens_in/out`, `duration_ms`, `reported_microusd`); sonst wird die Güte `unknown` gebucht.
- **Zuständigkeit:** KirOS wählt, TollGate informiert. Hartes Budget bleibt Sache der KiraBridge-Budgetprüfung; `owner_hard_stop` aus `tollgate_runtime` ist nur ein Signal.

## Tests aus KirOS-Sicht (Vorschlag)
1. Fassade enthält genau die sechs Namen, keine Schlüssel-/Anbieterbausteine.
2. Nicht erreichbares TollGate → `available: false`, kein Ausnahmefluss, kein Schlüssel im Ergebnis.
3. `tollgate_report_outcome` zweimal mit gleichem `evidence_ref` → ein Ereignis (`duplicate: true`).
4. Antwort mit `null`-Kosten wird nicht zu 0 umgerechnet.

## Was TollGate bereits liefert (getestet)
`tests/test_kiros_contract.py` (9) und `tests/test_g04_kiros_loop.py` (4, KirOS-Stand-in über denselben HTTP-Vertrag). Erst mit dieser Fassade (oder einem gleichwertigen Aufrufer) wird G04 gegen das echte KirOS prüfbar.

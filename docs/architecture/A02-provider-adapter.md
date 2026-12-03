# A02 – Provider-Adapter (Entwurf, Stand 2026-12-03)

Grundlage: B02 (Anbindungen), B05 (workflow_control-Vertrag), B07 (Empfehlung 1), R06 (Daten). Artefakt: `adapter_v2_prototype.py` (getestet).

## Prinzip
Neue Anbieter und Änderungen **ohne Änderung des TollGate-Kerns**: ein Adapter (Code) + ein Datensatz (Providerdatenbank, A01). Das vorhandene `ProviderAdapter`-Protocol (`status`, `execute`) bleibt unverändert gültig; v2 **erweitert** es, bricht es nicht.

## Vertrag `ProviderAdapterV2`
| Methode | Zweck | Ersetzt heute |
|---|---|---|
| `describe()` → `AdapterDescription` (id, Auth-Env-Namen, Basis-URL, Ops, high_risk, `price_provider_id`, Zugangsarten api/cli) | einzige Registrierungsquelle | `router._base_for`, `catalog.FAMILIES`, Distill-Glue, Registry-Listen |
| `status(**kw)` | Health-Karte (wie bisher, **nie Schlüsselwerte**) | unverändert |
| `execute(op, **kw)` | benannte Operation (chat, search, budget …) | unverändert |
| `propose_quote(req, prices, rev)` → `QuoteProposal` oder `None` | Kostenobergrenze in Micro-USD aus offiziellen Preiszeilen | neu (heute feste Quote je Adapter) |
| `extract_usage(response)` → `UsageReading` | Verbrauch aus einer Antwort (`measured/observed/estimated/unknown`) | `openai_compat`-Sonderfälle |
| `read_usage()` → `UsageReading` | Guthaben/Restkontingent-Endpunkt; ohne Quelle `unknown` | OpenRouter `credits`, Brave `quota` u. a. |

Abo-CLIs (codex/claude/grok): Zugangsart `cli`, `read_usage()` liefert den vorhandenen Plan-Snapshot (`plan_status`, Fenster/Reset); `propose_quote` = `None` (Abo hat keine Dollar-Obergrenze, wie `WORKFLOW-CONTROL.md` festhält).

## Regeln (aus Bestand und Recherche abgeleitet)
1. **Preisdaten schlagen Quotes nur vor.** `QuoteProposal` wird erst durch eine **vertraute Registrierung** (wie heute `WorkflowControl(registered_quotes=…)`) zur `Quote`. Ohne Preisdaten oder bei unbekannter Komponente → `None` → `UNBOUNDED_COST` (fail-closed).
2. **Höchster offizieller Preis gewinnt** (Stufen, Langkontext), nie ein Schätzwert; nur USD und `1M_tokens` rechnen, alles andere → `None` (Währung/Einheit unbekannt → keine Quote). Aufrundung auf ganze Micro-USD, Dezimal statt Float.
3. **Unbekannter Verbrauch bleibt unbekannt**: `cost_microusd=None`, `kind="unknown"`; nie 0 als Ersatz, nie mit measured vermischt (deckt sich mit `agent_events`).
4. **Keine Schlüssel in Rückgaben**; Schlüsselzugriff nur im Adapter über 4AllPass/Env (A05).
5. Fehler → bestehende `gateway.errors.ErrorClass` (`classify_http`), kein neues Fehlermodell.
6. Provider-Eigenheiten (Cloudflare 1010, Gemini High-Risk, Brave-Cache-Verbot) bleiben im Adapter bzw. als `high_risk`/Daten, nicht im Kern.

## Einführung ohne Bruch
- `LegacyAdapter(provider_id)` umhüllt jeden bestehenden Registry-Eintrag 1:1 (Prototyp), `deepseek.py` & Co. bleiben unangetastet; schrittweise echte Adapter für `openai_api`, `qwen`, Anthropic-/xAI-API.
- Eine `register(adapter)`-Stelle ersetzt die vier Registrierungsorte; `provider_ops.registry.get_ops/get_status` bleiben als Fassade bestehen (KiraBridge/MCP-Aufrufer unverändert).
- **Konformitätssuite** (`conformance(adapter)`) läuft für jeden Adapter: Protokoll, `describe`, Status ohne Schlüsselwert, Usage observed/unknown, Quote-Mathematik, Quote ohne/mit unbekanntem Preis = `None`, Stufen-Maximum.

## Test (Prototyp)
`PYTHONPATH=<tollgate src> python3.12 docs/architecture/adapter_v2_prototype.py` – 10 bestehende Registry-Provider (brave, deepseek, elevenlabs, google, minimax, nvidia, opencode_zen, openrouter, telegram, worker) + `FakeAdapter` (neuer Anbieter nur mit Adapter) bestehen die Suite, 0 Fehler, kein Netzwerk. Negativtest: Adapter, der einen Schlüsselwert in `status` ausgibt, wird erkannt. Ein erster Entwurf des Leak-Tests meldete zwei Fehlalarme (Variablennamen in Statusausgabe); ersetzt durch Vergleich mit tatsächlichen Umgebungs-Secrets.

## Offen
- `execute`-Parameter je Op vereinheitlichen (`chat` teils `message`, teils `messages`, B02) – im Adapter-Schritt, nicht im Vertrag.
- Streaming-Usage (`include_usage`) und Reasoning-/Cache-Tokens in `extract_usage` ausbauen (Preiskomponenten aus Datensatz).
- Authentisierung der Adapter-Registrierung (wer darf `register`/Quotes eintragen): A05.

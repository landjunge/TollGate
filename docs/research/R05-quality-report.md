# R05 – Qualitätskontrolle Providerdaten (Stand 2026-12-03)

Prüfskript: `python3 docs/research/qc_providers.py` (Repo-Root, benötigt `jsonschema`).

## Ergebnis
- 13 Datensätze (`docs/research/providers/*.json`): brave, claude, codex, deepseek, elevenlabs, google, grok, minimax, nvidia, openai_api, opencode_zen, openrouter, qwen.
- Schema-Validierung (Draft 2020-12, `tollgate-provider-data-v1`): 13/13 fehlerfrei.
- Quellenverweise: 1 hängender Verweis (qwen, `models`) behoben → `pricing`. Kein Eintrag mit Status ≠ unknown ohne Quelle. Kein Schlüsselmuster gefunden.
- Unbekannt statt geschätzt: 1–15 `unknown`-Felder je Anbieter (am meisten codex 15, grok 14, opencode_zen 10).
- Stichprobe OpenRouter: 28 Input-/Output-Preise gegen die Live-Modell-API (`/api/v1/models`) – 0 Abweichungen.

## Mängel (an R06/R07 übergeben)
1. **Kein `content_sha256`** in allen Quellen: Seiten wurden über WebFetch-Zusammenfassungen eines kleinen Modells gelesen, nicht als Rohbytes. Bestätigt sind nur maschinenlesbare Quellen (OpenRouter-API); alle anderen brauchen im Hausmeister (U-Aufgaben) einen Rohabruf mit Hash und Gegenprüfung.
2. **Quellenart**: grok `x_search` (docs.x.ai) als `third_party` markiert; nvidia: Preise/Limits nur aus Forum (derived/unknown), keine offizielle Preisliste für gehostete NIM; google AI-Pro-Preis aus Drittquelle (derived).
3. **Widerspruch**: openrouter Mindestaufladung (FAQ: keine Angabe, AGB: 5 USD) – offen.
4. **Einheitenlücken**: Stundenpreise (claude Code-Ausführung, grok STT), TTS/ASR/OCR nur näherungsweise; Schema braucht weitere Einheiten (A-Aufgabe: Schema v1.1).
5. **Lücken** (nicht schätzbar): Verbrauchs-/Guthaben-APIs fehlen bei brave, google, qwen, deepseek; absolute Abo-Kontingente nur bei wenigen Anbietern; Nutzungsbedingungen für Agenten/Parallelität bei openai_api, qwen unbekannt; `operations.measured` leer – eigene Messung folgt mit der TollGate-Verbrauchserfassung.
6. Offen aus R00: Lizenz der LiteLLM-Preisdatei.

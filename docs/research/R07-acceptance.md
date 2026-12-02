# R07 – Abnahme Recherche (Stand 2026-12-03)

**Urteil: als Grundlage der Serverdatenbank geeignet – unter Auflagen.** Struktur und Inhalt tragen; die Rohdaten sind noch nicht byte-verifiziert.

## Datenqualität
- 13 Anbieter, 451 Preiszeilen, 815 gekennzeichnete Datenpunkte, davon 93 (11,4 %) `unknown` – nicht geschätzt.
- Schema-Validierung 13/13, keine hängenden Quellenverweise, keine Schlüssel in den Daten.
- Offizielle Angaben (`official`) von abgeleiteten (`derived`, 2 Stellen) und eigenen Messwerten (`measured`, derzeit keine) getrennt.
- Nur OpenRouter ist gegen eine maschinenlesbare Live-Quelle bestätigt (28/28 Preise).

## Auflagen für Server (S) und Hausmeister (U)
1. Rohabruf mit `content_sha256` je Quelle, bevor Preise als `official` gelten; Gegenprüfung mit zweiter Quelle (genai-prices, OpenRouter-API).
2. Schema v1.1: Einheiten Stunde/1k Zeichen, Mindestaufladung als Struktur, Konfliktfeld für widersprüchliche Quellen.
3. Anbieter ohne maschinelle Verbrauchsschnittstelle (nvidia, qwen; brave nur Header) brauchen eigene Verbrauchsmessung in TollGate.
4. Quellen-Update-Wege: maschinenlesbar bei OpenRouter, OpenCode Zen (/models), MiniMax (token_plan/remains); sonst Seitenabruf + Changelog.

## Offene Fragen
- Absolute Abo-Kontingente (claude, codex, grok, google, minimax) sind nicht veröffentlicht → nur Plan-Snapshots des Clients (tollgate-plan-snapshot-v1) liefern sie.
- Agenten-/Parallel-Nutzungsbedingungen unbekannt: openai_api, qwen, grok Build, codex.
- Gemini-CLI-OAuth in Drittsoftware untersagt, Zugang zu Antigravity CLI umgezogen → Adapter-Entscheidung in A-Aufgaben.
- Brave-ToS verbietet Cachen der Ergebnisse → betrifft nur Suchergebnisse, nicht Preisdaten.
- Lizenz der LiteLLM-Preisdatei (R00) weiter ungeklärt.
- Nicht erfasst: telegram (kein Kostenträger), weitere KiraBridge-Agenten (Abgleich in B05).

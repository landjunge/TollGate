# S03 – Datenimport und Validierung

`tollgate.providerdb.importer` (`python -m tollgate.providerdb.importer <Datensatzordner> <db>`): liest `docs/research/providers/*.json`, prüft vor jedem Schreiben (Status ∈ official/measured/derived/unknown, Quellen vorhanden, bekannte Fakten mit Quelle, **Preis NULL ⇔ unknown**), schreibt alles in **einer** Revision, danach `verify`: Zeilenzahlen und **Inhalts-Hash** (nicht nur Anzahl) gleich Quelle, keine Fremdschlüsselfehler, keine geschlossenen Zeilen.

Ergebnis des Imports (Revision 1): 13 Anbieter, 74 Quellen, 36 Zugänge, 135 Modelle, 58 Tarife, 451 Preise, 88 Limits, 34 Verbrauchsschnittstellen, 13 operative Fakten; `unknown` bleibt `NULL`/`unknown`, nichts geschätzt.
Idempotent: gleicher Datensatz → keine neue Revision; anderer Inhalt → abgelehnt (Änderungen sind Aufgabe des Hausmeisters, A03), nichts zusammengeführt.
Tests `tests/test_providerdb_import.py` (10): Zählung, **alle 451 Preise zeilenweise gleich der Quelle**, Unbekanntes bleibt NULL, Wiederholung, anderer Inhalt abgelehnt (gleiche Anzahl, ein Wert geändert), drei ungültige Datensätze → nichts geschrieben, eindeutige offene Preisschlüssel; **Gegenproben:** `verify` erkennt verlorene Zeile und still geänderten Wert.
Bekannt: `variant` wird nur bei Schlüsselkollision aus `conditions` abgeleitet (Stand-in bis Schema v1.1, A04-Befund). Die Quellen tragen weiter keinen `content_sha256` (R05-Mangel 1). Vollständigkeit von OpenRouter (nur 14 Modelle) ist Sache des Hausmeisters (U01).

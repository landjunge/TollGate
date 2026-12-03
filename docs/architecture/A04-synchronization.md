# A04 – Synchronisation Server ↔ TollGate (Entwurf, Stand 2026-12-03)

Grundlage: A01 (Revisionen als Cursor), A03 (Ereignisse), Plan 71 (authentifiziertes HTTPS, versionierte Delta-Sync, Offline-Kopie; Sync Start + dreimal täglich + manuell). Artefakte: `provider-db-v1-sync.sql`, `sync_prototype.py` (getestet).

## Grundsätze
- **Einrichtung einseitig**: Server → Client, nur Lesen. Clients schreiben nie Providerdaten.
- **Lokale Kopie ist die Arbeitsgrundlage**: TollGate liest immer die lokale SQLite-Kopie (gleiches Schema wie der Server). Der Server wird nie im Aufrufpfad benötigt → Offline-Betrieb ist der Normalfall, nicht ein Sonderfall.
- **Persönliche Verbrauchsdaten werden nicht synchronisiert** (bleiben lokal im Ledger; Plan 71 „separat möglichst aktuell“ = eigener Kanal, nicht Teil dieser Spezifikation).
- Cursor = `revision.rev_id` (zeitunabhängig, keine Uhrenabhängigkeit); zusätzlich Cursor für `source_fetch` und `update_event`.

## Protokoll (Grundlage der API in S04, Authentisierung A05)
| Endpunkt | Zweck |
|---|---|
| `GET /v1/sync/manifest` | `epoch`, `schema`, `rev_max` – billige Prüfung; Client ist aktuell, wenn `rev == rev_max` |
| `GET /v1/sync/delta?since=N&fetch=F&event=E[&max_revs=K]` | Änderungspaket von Revision N bis `to_rev` |
| `GET /v1/sync/snapshot` | Vollbild (= Delta ab 0), für Erstinstallation und Neuabgleich |
**Bundle**: `{schema, epoch, from_rev, to_rev, rev_max, tables{…}, sha256}`; `sha256` über kanonisches JSON. Zeilen werden per Primärschlüssel ersetzt (idempotent); `update_event` nur eingefügt (unveränderlich).
**Seitenweise** nach ganzen Revisionen (`max_revs`): Schließungen *nach* `to_rev` werden maskiert (Zeile bleibt offen, bis ihre Revision geliefert wird) → nach jeder Seite ist die lokale Kopie ein gültiger früherer Serverstand, nie ein Mischzustand.

## Ablauf Client (`client_sync`)
Auslöser: App-Start, ca. alle 8 h (dreimal täglich, mit Zufallsversatz), manuell. Prüfen → Seiten holen → je Seite: Hash prüfen, Schema ≤ unterstütztem, `epoch` gleich, `from_rev == lokaler Cursor`, dann **eine Transaktion** (Zeilen + Cursor). Erst danach rückt der Cursor vor.

## Fehlerbehandlung
| Fall | Verhalten |
|---|---|
| Server/Netz nicht erreichbar | lokale Kopie unverändert nutzbar; `last_error`, Fehlerzähler; Wiederholung mit Backoff (1 min … max. 6 h) |
| Hash falsch / Paket beschädigt | verwerfen, nichts übernommen, erneut holen; ab 3 Fehlschlägen Ereignis `problem` |
| Absturz während Übernahme | Transaktion rollt zurück, Cursor unverändert, nächster Lauf wiederholt |
| `epoch` geändert (Server aus Backup wiederhergestellt/neu aufgebaut) | Client erkennt es, verwirft nichts stillschweigend; **Voll-Neuabgleich** per Snapshot |
| Server-Schema neuer als Client | Übernahme verweigert, Hinweis „TollGate aktualisieren“; alte Kopie bleibt in Gebrauch |
| Nicht zusammenhängendes Delta | abgelehnt (`not_contiguous`) → Snapshot |
| Alter der Kopie | `last_ok_at` wird angezeigt (Warnhinweis nach z. B. 7 Tagen); **blockiert nie** Aufrufe (Datenalter ist Information, kein Stopp) |

## Test (`python3 docs/architecture/sync_prototype.py`, 12 Prüfungen, kein Netzwerk)
Erstabgleich identisch (Fingerabdruck aller aktuellen Zeilen); Offline: Kopie unverändert + Fehler vermerkt; beschädigtes Paket abgelehnt; Absturz mitten in der Übernahme → Rollback; seitenweise (1 Revision je Seite) konvergiert auf Serverstand; wiederholter Sync idempotent; Ereignisse repliziert; **Seitengrenze**: ausstehende Schließung maskiert, angewandte sichtbar, keine Zukunftszeilen — plus **Gegenprobe** (ohne Maskierung wird die Zeile zu früh geschlossen, Test schlägt dann an); Epochenwechsel erkannt; Voll-Neuabgleich nach Restore; neueres Schema verweigert. Größe: Vollbild 0,76 MB JSON, Delta für 3 Änderungen 20,8 KB.

## Befunde aus der Entwicklung (Korrekturen an A01/A03)
Beim Schärfen des Seitengrenzen-Tests zeigte sich, dass **für 66 Schlüssel (Modell × Komponente) mehrere offene Preiszeilen** existieren (z. B. Schnellmodus, 1-Stunden-Cache, Regionen, Kontextstufen) und `conditions` nur freier Text ist. Damit waren der Schlüssel in `update_price` (A01) und der Diff im Hausmeister (A03) mehrdeutig (`LIMIT 1`, vermischte Stufen) – der A03-Test hatte das nicht gezeigt, weil OpenRouter nur eine Zeile je Schlüssel hat. Korrektur: `price.variant` (stabiler Schlüssel, `''` = Basispreis) und Unique-Index über (Anbieter, Modell, Komponente, Stufe, **variant**, Einheit); Extraktoren verwalten nur die Zeilen ihrer Variante. Im Prototyp wird `variant` bei Kollisionen aus `conditions` abgeleitet (22 von 451 Zeilen) – das ist nur ein Hilfsmittel: **Schema v1.1 muss `variant` explizit liefern.** Außerdem `source.rev_from` ergänzt (Quellen erscheinen im Delta). Alle vier Prototypen laufen nach der Änderung.

## Offen
- Authentisierung/Transport des Sync (A05); Signatur der Bundles (Integrität gegen Manipulation auf dem Weg ist über TLS gedeckt, Server-Signatur optional).
- Ob Ereignisquittierung (`ack_at`) je Client lokal bleibt (Vorschlag: ja, nicht synchronisiert).
- Verbrauchs-Kanal (separat, eigene Spezifikation in A06).

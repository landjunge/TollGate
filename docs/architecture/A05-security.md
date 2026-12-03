# A05 – Sicherheit (Authentifizierung, Verschlüsselung, Rechte, 4AllPass)

Grundlage: A01–A04, Plan 71/75, Bestand B04/B05 (`consumers.py`: scrypt-Hashes, `admin`-Flag, Ablehnung offener Public-Binds; `redact.py`). Artefakt: `security_prototype.py` (11 Prüfungen, kein Netzwerk).

## Grundsätze
1. **Schlüssel gehören nicht in die Tarif-DB.** Die Preisdatenbank enthält ausschließlich öffentliche Anbieterdaten. Zugangsdaten (Anbieter-Schlüssel, Sync-Token) liegen nie dort, nie in Bundles, nie in Ereignissen.
2. **Zwei getrennte Speicher auf dem Server:** `provider.db` (Tarifdaten, synchronisiert) und `auth.db` (Principals, Audit; wird nie synchronisiert, nie in Backups der Tarifdaten gemischt).
3. **Verweigern ist Standard** (deny by default), unbekannte Aktion = verweigert.
4. Keine Drosselung/Sperrzeiten (Projektregel „keine Bremsen“): Schutz durch Authentisierung, Rollen, Widerruf und Audit, nicht durch Rate-Limits.

## Transport und Verschlüsselung
- Sync nur über **HTTPS (TLS ≥ 1.2)**, Zertifikat des Servers wird vom Client geprüft; kein Klartext-HTTP, kein Verzicht auf Prüfung per Schalter. Zertifikat über den Reverse-Proxy (S-Aufgaben); Details Betrieb: S05/S07.
- Integrität der Pakete: SHA-256 im Bundle (Schutz gegen Beschädigung, A04), gegen Manipulation auf dem Weg schützt TLS. Optionale Server-Signatur bleibt zurückgestellt (braucht eine Kryptobibliothek außerhalb der Standardbibliothek; erst bei Bedarf, etwa Spiegelserver).
- Ruhende Daten: Tarifdaten sind öffentlich → keine Verschlüsselung nötig. `auth.db` enthält nur scrypt-Hashes (Dateirechte 0600, Besitzer Dienstkonto). Backups mit `auth.db` werden verschlüsselt abgelegt (S06).

## Authentisierung
- Token `id:secret` (192 Bit, `secrets.token_urlsafe(24)`), einmalig angezeigt, gespeichert nur als **scrypt-Hash mit Salt** (gleiches Verfahren wie `consumers.py`, N=2^14). Vergleich zeitkonstant; unbekannte IDs kosten dieselbe Rechenarbeit (kein Hinweis, ob eine ID existiert).
- Widerruf: `enabled=0` wirkt sofort (Test 5). Rotation: neues Token anlegen, altes sperren.
- Client-Token liegt bevorzugt in **4AllPass**, sonst Umgebungsvariable oder Datei mit Modus 0600; der Client verweigert eine Token-Datei, die für Gruppe/Andere lesbar ist (Test 10).

## Rollen
| Rolle | Darf |
|---|---|
| `reader` (TollGate-Client) | `sync.read` |
| `operator` (Daniel) | + `held.release/reject`, `event.ack`, `update.run` |
| `admin` | + `token.manage`, `adapter.register` |
| Hausmeister | kein HTTP-Principal: läuft serverintern, schreibt Daten nur über die A03-Pipeline |

Beantwortet die offenen Punkte: **`held_change` gibt nur `operator`/`admin` frei**, der Handelnde steht im Ereignis und im Audit (Test 4); **Adapter-Registrierung und Quotes** (A02) nur `admin` (vertrauenswürdige Registrierung; `propose_quote` bleibt Vorschlag). Ereignisquittierung (`ack_at`) bleibt je Client lokal und wird nicht synchronisiert.

## Audit
`audit` ist append-only (Trigger verbieten UPDATE/DELETE, Test 6). Protokolliert Principal, Aktion, erlaubt/verweigert, Detail (z. B. `held_id`). **Nie** Token oder Schlüssel; Fehlertexte laufen vorher durch `redact_secrets`.

## Schlüsselschutz (Anbieter-Zugänge) und 4AllPass
- Schlüssel verlassen 4AllPass/den Geschützten Ausführer nicht. Adapter fragen den Zugriff nur über `protected_executor` (Bestand `tollgate_adapter.py`: Quote → `reserve` → `dispatch`); Rückgaben von `status`/`extract_usage` enthalten keine Schlüssel (A02-Leak-Test).
- Der Hausmeister (Preisquellen abrufen) braucht **keine** Anbieter-Schlüssel: Preisseiten und OpenRouter-`/models` sind öffentlich. Bezahlte Verbrauchsabfragen (Guthaben-APIs) laufen über Adapter im Client mit Schlüssel aus 4AllPass, nicht über den Server.
- Der Server kennt keine Nutzerschlüssel, der Sync überträgt keinen Verbrauch (A04). Damit kann ein Serverschaden keine Anbieter-Konten öffnen.
- Offen für 4AllPass: ob das Sync-Token dort als eigener Zugangstyp geführt wird (Frage an 4AllPass-Stand, keine Änderung dort ohne Abgleich).

## Test (`PYTHONPATH=src python3 docs/architecture/security_prototype.py`)
11 Prüfungen: Reader synchronisiert; fehlendes/falsches/unbekanntes Token verweigert; Reader kann nicht freigeben, Operator nicht Tokens verwalten; Freigabe schreibt Akteur in Ereignis und Audit; Widerruf sofort; Audit unveränderbar; `redact_secrets` entfernt zurückgespiegelte Schlüssel; **Tarif-DB samt Bundle enthält weder Schlüssel noch Token noch Token-Hashes**; `auth.db` enthält keine Klartexte; **Gegenprobe**: der Scanner findet unredigierte Schlüssel (sonst wäre Test 8 wertlos); Dateimodus-Prüfung.

## Grenzen / offen
- TLS und Reverse-Proxy sind nicht im Prototyp getestet (kein Netzwerk) → S05/S07, Abnahme in S08.
- Der Prototyp prüft Rollen in-process; die HTTP-Anbindung (FastAPI-Dependency) folgt in S04/S05 und muss denselben `authorize`-Pfad nutzen.
- `redact_secrets` maskiert auch lange Zeichenfolgen pauschal; für Tarifdaten (Modellnamen < 32 Zeichen) unkritisch, aber bei langen Modell-IDs in Fehlertexten prüfen.

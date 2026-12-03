# G01–G06 – Gesamtabnahme (Stand 2026-12-03)

**Ergebnis: technisch abgenommen für alles, was ohne fremde Zuständigkeit möglich war; Gesamtabschluss NICHT erteilt** – sieben Punkte brauchen Entscheidungen oder Arbeit in anderen Produkten (siehe „Blockierende offene Mängel“). Alle Nachweise sind getestet und eingecheckt; nichts wird als bestanden gezählt, was nicht gelaufen ist.

## Nachweise
| G | Kriterium | Nachweis | Ergebnis |
|---|---|---|---|
| G01 | Ende-zu-Ende: Providerquelle → Hausmeister → Serverdatenbank → Sync → TollGate | `scripts/g01_live_chain.py` **auf dem vServer, 9/9**: echter HTTPS-Abruf (458 Modelle, SHA-256) → authentifizierter HTTP-Abgleich in eine frische Kopie (1811 Preise, **jede Zeile gleich Produktion**) → Hausmeister auf Produktionskopie mit den Live-Bytes **konvergiert 14 → 0 Abweichungen**, zweiter Lauf unverändert → Kosten eines Aufrufs aus der lokalen Kopie = Live-Preis × Nutzung → Budget (Modus warn blockiert nicht) → Kosten je Erfolg. Offline-Gegenstück: `tests/test_integration_chain.py` | erfüllt (Client und Server auf **demselben** Host, Loopback; ein Abgleich von einem anderen Gerät war nicht möglich) |
| G02 | Sicherheit/Rechte inkl. 4AllPass; keine Schlüssel in Logs oder Tarifdatenbank | `scripts/g02_security_scan.py`: Server (provider.db, auth.db, Backups, **Journal 113 Zeilen**) mit den echten Token-Werten als Suchmuster **0 Treffer**, Scanner-Gegenprobe positiv; `src docs scripts README*` 0 Treffer; live mit **Reader-Token**: Daten/Sync 200, `held`, `admin/status`, `admin/principals`, `held/release` **403**, ohne Token 401, 20 Ablehnungen im Audit (ohne Token-Text), Dateimodi 600/700; Rechte-/Schlüsseltests in CI | erfüllt; **4AllPass-Anbindung nicht umgesetzt** (nur Referenzen, Mangel 4) |
| G03 | Kosten/Kontingent/Budget inkl. paralleler Agenten, Reservierungen, unbekannter Verbrauch, Ausfälle | `tests/test_g03_cost_budget.py` (15, echtes `workflow_control`): 16 Threads und 5 Prozesse gegen ein Budget für 3/2 Reservierungen → genau 3/2 reserviert, **nie über dem Limit, auch nicht kurzzeitig**; Abrechnung gibt den Rest frei; **neu `release()`** gibt ungenutzte Reservierungen zurück (Rennen Freigabe↔Versand hat genau einen Sieger); unbekannter Ausgang hält das Maximum bis zum Beleg; Überschreitung sperrt nur die eigene Spur; Neustart; Stop-only unberührt; Quotes nur für begrenzbare Preise; Quote-Marge gegen Preisbewegung | erfüllt |
| G04 | KirOS: Modellauswahl, Ressourcenlimits, Rückmeldung | `tests/test_g04_kiros_loop.py` (4) + `test_kiros_contract.py` (9): **Stand-in** für KirOS nutzt nur den HTTP-Vertrag, wählt nach gemessenen Kosten je Erfolg (Modellwahl verbessert sich aus gemeldeten Ergebnissen), respektiert `owner_hard_stop`, Parallelitätswarnung, idempotente Rückmeldung | **nur TollGate-Seite**; echtes KirOS ruft nichts auf (Mangel 7) |
| G05 | Betrieb/Wiederherstellung: Offline, Quellen-/Serverausfall, Backup, Migration, Wiederanlauf | `scripts/g05_live_ops.py` **auf dem vServer, 12/12**: Serverausfall mit syncendem Client (Fehler gezählt, Kopie unversehrt), Neustart, Erholung; Backup geprüft; **echte Wiederherstellung** mit neuer Epoche, Client heilt sich selbst; Migration auf Kopie + Ablehnung neueres Schema; Start nach Reboot/Timer eingerichtet. Quellenausfall: `scripts/hausmeister_acceptance.py` 16/16 | erfüllt (Reboot des Servers selbst nicht ausgelöst) |
| G06 | UI-Konsistenz, Regression, GitHub-Dokumentation, Nachweise, offene Mängel | Gesamtsuite **695 bestanden / 1 übersprungen** (539 vor Beginn) inkl. echter Browserprobe (9 Prüfungen), CI 3.11/3.12 je PR grün; Dokumentationsindex `docs/server/README.md`, README DE/EN (Statuszeile + Link, Kopf unberührt), Prüfskripte eingecheckt | erfüllt; UI als Web-Nachbau, Abgleich mit KiraBridge-UI offen |

## Beim Abnehmen gefundene Fehler (alle behoben und durch Test abgesichert)
1. Backups ließen `-wal`/`-shm` liegen (erst der Live-Lauf).
2. Sync-Paket mit Hausmeister-Preisänderung scheiterte am Client (FK-Reihenfolge) – erst die Ende-zu-Ende-Kette.
3. Zwei Wettläufe bei gleichzeitiger Erstöffnung der Datenbank (Schema doppelt, `database is locked`).
4. Ausgeblendete Seitenleiste ließ die Mitte auf 24 px schrumpfen (nur im echten Browser sichtbar).
5. Ein Commit überschrieb die bestehende Fassade `tollgate.accounting` (die Gesamtsuite hat es gemeldet).
6. Geldrechnung mit Fließkomma bei der Quote-Marge (Rundungsfehler 1 µUSD) → Decimal.
7. **Falsche Aussage in meinen Docs:** „Zugriff per SSH-Tunnel“ – Portweiterleitung ist auf dem vServer verboten; korrigiert.
8. Live-Befund (kein Fehler, aber relevant): **Preise bewegen sich zwischen den Tagesläufen** (14 von 1410 OpenRouter-Zeilen binnen etwa einer Stunde, −50 % bis +8 %). Folge: Quotes brauchen eine Marge (`propose_quote(margin=…)`, Standard 0 – Betreiberentscheidung offen); der Hausmeister konvergiert beim nächsten Lauf.

## Blockierende offene Mängel (Gesamtabschluss nicht möglich, bis entschieden/umgesetzt)
1. **Kein Clientzugang von außen:** SSH-Weiterleitung verboten, Caddy-Route nicht eingerichtet (Caddyfile gehört 4AllPass), TLS ungetestet. Ohne das gibt es **keinen echten Abgleich eines Geräts mit dem Server**. *Entscheidung nötig:* Caddy-Block bei 4AllPass abstimmen (oder sshd-Policy).
2. **KiraBridge-/KirOS-Seite fehlt:** niemand ruft den Vertrag auf und sendet Ergebnisse (Übergabe liegt in `docs/contracts/kiros-tollgate-v1.md`). *Abstimmung mit der KiraBridge-Entwicklung nötig.*
3. **Nutzungserfassung nicht verdrahtet** (Admit/Invoke, `agent_events` → `accounting.db`): Verbrauchsansichten bleiben ohne externe Meldung leer.
4. **4AllPass-Anbindung:** Token-/Schlüsselbezug und Zugangstyp nicht umgesetzt.
5. **Nur eine Quelle automatisiert** (OpenRouter, 458 Modelle). Für die anderen 12 Anbieter fehlen Adapter; ihre Daten stammen aus der Recherche (Seiten ohne Rohabruf-Hash, R05-Mangel 1) und altern ohne Hausmeister.
6. **Anbieter-Guthaben/-Verbrauch** (Adapter `read_usage`) nicht angebunden; Guthabenstände nur manuell.
7. **Schema v1.1 (A08 Schritt 0) nie umgesetzt:** `variant` weiter aus Freitext abgeleitet, Einheit `character` mehrdeutig, keine Einheiten für Stunde/Bild/… als Regeln, Quellfelder für Rohabruf.

## Weitere offene Punkte (nicht blockierend)
`auth.db`-Backup unverschlüsselt, Timer sichert nur `provider.db`; Firewall/fail2ban nicht gelesen (kein root); Reboot des Servers nicht ausgelöst; 445 `model_added`-Ereignisse nach dem Erstlauf (laut, UI braucht Gruppierung); Plausibilitätsgrenzen (+300 %/−50 %) sind Annahmen; Migrationen nur mechanisch getestet (keine echte Version 2); Lizenz der LiteLLM-Preisdatei und OpenRouter-Mindestaufladung (FAQ ↔ AGB) ungeklärt; UI ohne Diagramme, „K-Kennzeichnungen“ gedeutet; echte Workflow-Quotes für bezahlte Adapter nicht registriert (4AllPass-Demo nutzt weiter die synthetische Null-Quote).

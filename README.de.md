<!-- readme-header-v1: Kopf nach ThreadDesk docs/contracts/readme-header-v1.md. Nicht von Hand umgestalten; scripts/readme_header.py apply/check verwenden. -->

<p align="center"><a href="README.md">English</a> &nbsp;|&nbsp; <strong>Deutsch</strong></p>

<p align="center">
  <img src="assets/readme/normalized/TollGate-large.svg" alt="TollGate" width="256" height="256">
</p>

<p align="center">
  <a href="https://github.com/landjunge/KiraBridge/blob/main/README.de.md" title="KiraBridge"><img src="assets/readme/normalized/KiraBridge-small.svg" alt="KiraBridge" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/ThreadDesk/blob/main/README.de.md" title="ThreadDesk"><img src="assets/readme/normalized/ThreadDesk-small.svg" alt="ThreadDesk" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/4AllPass/blob/main/README.de.md" title="4AllPass"><img src="assets/readme/normalized/4AllPass-small.svg" alt="4AllPass" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/AgentAuthority/blob/master/README.de.md" title="Agent Authority"><img src="assets/readme/normalized/Agent-Authority-small.svg" alt="Agent Authority" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/BlockDesign/blob/main/README.de.md" title="BlockDesign"><img src="assets/readme/normalized/BlockDesign-small.svg" alt="BlockDesign" width="48" height="48"></a>
  &nbsp;
  <a href="https://github.com/landjunge/KirOS/blob/main/README.de.md" title="KirOS"><img src="assets/readme/normalized/KirOS-small.svg" alt="KirOS" width="48" height="48"></a>
</p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/TollGate-dark.svg"><img src="assets/design/wordmarks/TollGate-light.svg" alt="TollGate" width="280"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <img src="assets/readme/download-macos-apple-silicon.svg" alt="macOS Apple Silicon: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-macos-intel.svg" alt="macOS Intel: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-debian-server.svg" alt="Debian Server: In Vorbereitung / Coming soon" width="190" height="52">
</p>
<p align="center"><a href="https://github.com/landjunge/TollGate/archive/refs/heads/main.zip">Quellcode herunterladen / Download source ZIP</a></p>
<!-- AUTO-DOWNLOADS:END -->

<p align="center"><strong>Eine Sicherheitsschranke für KI-Agenten.</strong></p>

<!-- family-discovery-v1 -->
## Einstieg

**Bestimme, welche KI-Aufrufe erlaubt sind und wie viel sie kosten dürfen.**

TollGate ist wie ein Ausgabenlimit mit einer Schranke davor. Wenn ein Agent zum Beispiel immer wieder dasselbe Werkzeug aufruft, kann TollGate diese Aufrufe stoppen und anzeigen, warum es sie erlaubt oder blockiert hat. Das gilt für Aufrufe, die durch TollGate laufen, nicht für Zugriffe am System vorbei.

In der Family verwaltet [4AllPass](https://github.com/landjunge/4AllPass) die Zugänge. TollGate kümmert sich darum, welche Modelle genutzt werden und welche Grenzen gelten. Du kannst TollGate aus dem Quellcode ausprobieren, auch mit einer Demo ohne Anbieterschlüssel. Der durchgängige Ablauf mit den anderen Tools ist noch in Entwicklung.

[KiraBridge Family: Übersicht](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

**Mitmachen:** [Offene Aufgaben und Fehler ansehen](https://github.com/landjunge/TollGate/issues).

**Erste Aufgaben zum Mitmachen:** [Demo ohne Schlüssel ausprobieren](https://github.com/landjunge/TollGate/issues/98) · [Quellarchiv besser erklären](https://github.com/landjunge/TollGate/issues/99).

## Nutzen

TollGate prüft Modell- und Werkzeugaufrufe, die über seinen eingerichteten Gateway laufen. Es kann wiederholte Aufrufe stoppen, Nutzungsgrenzen anwenden und zeigen, warum ein Aufruf erlaubt oder blockiert wurde. Das hilft etwa, wenn ein Agent dasselbe Werkzeug immer wieder aufruft. Anbieterrechnungen und fremde Terminalprozesse liegen außerhalb dieser Kontrolle.

## Funktionen und Stand

| Stand | Umfang |
| --- | --- |
| Im Quellcode verfügbar | **Protect** begrenzt und sperrt neue Aufrufe, **Route** nutzt den Zustand eingerichteter Anbieter und Ausweichwege, **Prove** simuliert Ausfälle und Wiederanlauf. Lokales Dashboard, OpenAI-kompatibler Gateway, MCP und n8n sind dokumentiert. TollGates MCP bietet außerdem eine begrenzte, schreibgeschützte Seite des versionierten K03-Modellfähigkeitskatalogs; ein Katalogmodus lädt keine Anbieterzugangsdaten. |
| Experimentell | Die Workflow-Kontrolle erfasst Reservierungen, Stopps und Nutzung für angeschlossene Adapter. Die synthetische Demo läuft ohne Anbieterschlüssel. Eine Anbieter-Tarifdatenbank mit Server, täglichen Aktualisierungen, Offline-Abgleich, Kosten- und Budgetbuchhaltung und einem Kostenbereich (`/workspace`) ist in Entwicklung und läuft nur, wenn sie eingerichtet ist. Der macOS-AppKit-Host und die Einbettung in die Family sind Entwicklungsstand. |
| Geplant | Ein live abgestimmter Ablauf mit KiraBridge und 4AllPass sowie belegte Nutzungsdaten für weitere Anbietertarife. |

### Herkunft eines Verbrauchsbelegs

Eine [K07-Verbrauchsmeldung](docs/contracts/kiros-tollgate-v1.md) kann den KiraBridge-Auftrag als `work_id` angeben (`tw-` und 32 kleine Hexadezimalzeichen). TollGate speichert die Angabe separat bei der ersten Buchung. Nach einer verlorenen Antwort muss die Wiederholung dieselbe `evidence_ref` verwenden. Bei widersprüchlicher Zuordnung liefert TollGate `duplicate: true` und `work_id_status: conflict`. Belege ohne ursprüngliche Zuordnung bleiben ungebunden. Die Angabe erteilt keine Rechte und verändert weder Preise noch Abrechnung.

Die lokale Python-Funktion `record_usage` übernimmt eine gültige Auftragskennung über das optionale Schlüsselwort `work_id` in den zugehörigen Audit-Eintrag. Freie Metadaten können die Kennung nicht setzen. Sie erteilt keine Rechte, verhindert keine Doppelbuchungen und ändert keine Zähler.

### Modellkatalog und macOS-Dashboard

Im [Katalogmodus](docs/MCP.md#central-model-catalogue) bietet TollGate mit `--catalog-only` ausschließlich die schreibgeschützte Abfrage `keys_kiros_capabilities` an. Der [Groq-Datensatz](docs/research/providers/groq.json) umfasst vier Modelle. Für GPT-OSS 120B und 20B enthält er veröffentlichte Preise. Für die beiden Llama-Modelle bleiben die Enterprise-Preise unbekannt. TollGate setzt dafür keine Nullkosten an.

Im nativen macOS-Dashboard sitzt der Magnetschalter in der Kopfzeile neben „Weitere Werkzeuge“.

**Buchung im Entwicklungsstand prüfen.** Die `work_id` verweist auf den Auftrag, die `evidence_ref` auf eine einzelne Verbrauchsmeldung. Zwei Aufrufe für denselben Auftrag können unterschiedliche Kosten verursachen. Vergleiche die Belege, bevor du die Beträge addierst.

## Downloads

Die Quellversion ist **1.0.12**. Das [Ankündigungsrelease](https://github.com/landjunge/TollGate/releases/tag/announce-public) enthält keine Installer. Das Quellcode-ZIP oben ist der Einstieg für die lokale Einrichtung.

Der [manuelle Intel-Workflow](.github/workflows/intel-candidate.yml) akzeptiert nur die Erstanlage von `build/intel-<sha>` am geprüften Commit (40 kleine Hexadezimalzeichen). Der Branch bleibt dauerhaft reserviert. Nur der erste Versuch darf bauen. Das Actions-Artefakt enthält die ad hoc signierte App für macOS 13+ als ZIP, Prüfbericht und SHA-256-Prüfsummen. Es wird kein Release veröffentlicht. Die App erwartet ein vorhandenes `~/tollgate/.venv/bin/python` im Home des aktuellen Benutzers und führt vor dem Backendstart `--check` aus. [Laufzeit und Prüfung](native/macos/README.md#intel-kandidat)

## Installation

Mit Python 3.11+ und der passenden [Lizenz](LICENSE) lässt sich die lokale Protect-Demo aus dem Quellordner starten:

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
./scripts/ten-minute.sh
```

Die Demo zeigt eine blockierte Werkzeugschleife und das Ergebnis im lokalen Dashboard unter `http://127.0.0.1:8787/dashboard`. Echte Anbieteraufrufe benötigen eingerichtete Konten. [Schnellstart](docs/QUICKSTART.md)

## Dokumentation

[Benutzerhandbuch](docs/USER_GUIDE.md) · [Workflow-Kontrolle](docs/WORKFLOW-CONTROL.md) · [Anbieterdaten und Kosten](docs/server/README.md) · [MCP](docs/MCP.md) · [macOS-Entwicklungshost](native/macos/README.md) · [Technische und historische Referenz](docs/README-REFERENCE-20261130.de.md) · [Webseite](https://tollgate.netzwerkpunkt.de/)

## Lizenz

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, eigener privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis beziehungsweise gesonderte Lizenz des Rechteinhabers. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz; eine anwaltliche Prüfung wurde nicht durchgeführt. Frühere MIT-Rechte an historischen TollGate-Fassungen bleiben bestehen. Vorhandene Downloads und ältere Releases können noch unter ihren damaligen Bedingungen stehen; diese Änderung schreibt ihre Lizenz nicht rückwirkend um.

Produktidee und Architektur: **Daniel Filipek (landjunge)**. KI unterstützt Implementierung und Dokumentation. Die dokumentierten Prüfungen ersetzen kein unabhängiges Sicherheitsaudit; nachvollziehbare Reviews sind willkommen.

Ein vertrauenswürdiger lokaler Adapter kann nach einer bestätigten Budget- oder Freigabesperre vor dem Versand ausdrücklich einen Folgeversuch reservieren. Dieser bleibt an dieselbe Anfrage, denselben Zugang und dieselbe Kostenschätzung gebunden. TollGate prüft die Freigabe und reserviert den Betrag erneut. Nach Versand oder bei unklarem Ausgang ist diese Fortsetzung gesperrt.

Mit `tollgate workflow-budget PROJEKT WORKFLOW WORKER` liest du das verbleibende Budget eines Workers im konkreten Workflow. `--consumer CONSUMER --limit-usd 10` setzt für diesen Workflow ein absolutes Limit von 10 USD. Verbuchter Verbrauch bleibt erhalten. Für die ausdrückliche Erhöhung eines bestehenden Limits ist zusätzlich `--authorize-increase` erforderlich.

Die gespeicherte OpenRouter-Guthabenanzeige für KirOS prüft die Zugangsreferenz des gewählten Kontos gegen den neuesten Beleg. Sie zeigt den Zeitpunkt des Belegs und meldet das Guthaben als nicht verfügbar, wenn die Herkunft fehlt oder sich die Kontobindung geändert hat. Die Anzeige löst keine Anbieterabfrage aus.

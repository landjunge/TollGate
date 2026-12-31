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

<!-- README-MEDIA:START -->
## Einblicke

_Aktuelle Aufnahmen der neuen nativen macOS-Oberfläche folgen._

<!-- README-MEDIA:END -->


<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/design/wordmarks/TollGate-dark.svg"><img src="assets/design/wordmarks/TollGate-light.svg" alt="TollGate" width="280"></picture></p>

<!-- AUTO-DOWNLOADS:START -->
<p align="center">
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg" title="macOS Apple Silicon PKG 1.0.12.1230.3 preview-1.0.12-bb1d7839"><img src="assets/readme/download-macos-apple-silicon.svg" alt="Download macOS Apple Silicon PKG 1.0.12.1230.3" width="190" height="52"></a>
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg" title="macOS Intel PKG 1.0.12.1230.2 preview-1.0.12-bb1d7839"><img src="assets/readme/download-macos-intel.svg" alt="Download macOS Intel PKG 1.0.12.1230.2" width="190" height="52"></a>
  &nbsp;
  <img src="assets/readme/download-windows.svg" alt="Windows: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <img src="assets/readme/download-linux-desktop.svg" alt="Linux Desktop: In Vorbereitung / Coming soon" width="190" height="52">
  &nbsp;
  <a href="https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-bb1d7839-debian-server-amd64.deb" title="Debian Server preview-1.0.12-bb1d7839"><img src="assets/readme/download-debian-server.svg" alt="Download Debian Server" width="190" height="52"></a>
</p>
<p align="center"><a href="https://github.com/landjunge/TollGate/archive/refs/heads/main.zip">Quellcode herunterladen / Download source ZIP</a></p>
<!-- AUTO-DOWNLOADS:END -->

<p align="center"><strong>Eine Sicherheitsschranke für KI-Agenten.</strong></p>

<!-- family-discovery-v1 -->
## Einstieg

**Bestimme, welche KI-Aufrufe erlaubt sind und wie viel sie kosten dürfen.**

TollGate ist wie ein Ausgabenlimit mit einer Schranke davor. Wenn ein Agent zum Beispiel immer wieder dasselbe Werkzeug aufruft, kann TollGate diese Aufrufe stoppen und anzeigen, warum es sie erlaubt oder blockiert hat. Das gilt für Aufrufe, die durch TollGate laufen, nicht für Zugriffe am System vorbei.

In der Family verwaltet [4AllPass](https://github.com/landjunge/4AllPass/blob/main/README.de.md) die Zugänge. TollGate kümmert sich darum, welche Modelle genutzt werden und welche Grenzen gelten. Vorabpakete für macOS und Debian stehen unter [Downloads](#downloads). Aus dem Quellcode kannst du auch eine Demo ohne Anbieterschlüssel starten. Der durchgängige Ablauf mit den anderen Tools ist noch in Entwicklung.

[KiraBridge Family: Übersicht](https://github.com/landjunge/KiraBridge-Family#readme)

**Mitmachen:** [Offene Aufgaben und Fehler ansehen](https://github.com/landjunge/TollGate/issues).

**Erste Aufgaben zum Mitmachen:** [Demo ohne Schlüssel ausprobieren](https://github.com/landjunge/TollGate/issues/98) · [Quellarchiv besser erklären](https://github.com/landjunge/TollGate/issues/99).

## Nutzen

TollGate prüft Modell- und Werkzeugaufrufe, die über seinen eingerichteten Gateway laufen. Es kann wiederholte Aufrufe stoppen, Nutzungsgrenzen anwenden und zeigen, warum ein Aufruf erlaubt oder blockiert wurde. Das hilft etwa, wenn ein Agent dasselbe Werkzeug immer wieder aufruft. Anbieterrechnungen und fremde Terminalprozesse liegen außerhalb dieser Kontrolle.

## Funktionen und Stand

Die macOS-Quellversion bietet ein Dashboard (⌥0) mit Tageskosten, Aufrufen, geschützten Agenten, Fehlern und Budgetständen. Ein Klick auf eine Kennzahl öffnet den passenden Bereich. Die neun bisherigen Ansichten (⌥1 bis ⌥9) behalten ihre Kürzel und gruppieren zusammengehörige Daten in Karten.

Im Quellstand bieten die Showboxen neben den Kampagnen die Reiter Filme (jede Minute eine zufällige Demo: allgemeine und eigene der App), Hilfe, News und Extras.

Workflow-Reservierungen können an die Kontoreferenz von OpenRouter gebunden werden. Nur eine zulässige, nachweislich unversandte Ablehnung erlaubt einen eindeutigen Folgeversuch. Der Katalogdienst allein gibt keine kostenpflichtigen Anfragen frei.

| Stand | Umfang |
| --- | --- |
| Im Quellcode verfügbar | **Protect** begrenzt und sperrt neue Aufrufe, **Route** nutzt den Zustand eingerichteter Anbieter und Ausweichwege, **Prove** simuliert Ausfälle und Wiederanlauf. Lokales Dashboard, OpenAI-kompatibler Gateway, MCP und n8n sind dokumentiert. TollGates MCP bietet außerdem eine begrenzte, schreibgeschützte Seite des versionierten K03-Modellfähigkeitskatalogs; ein Katalogmodus lädt keine Anbieterzugangsdaten. |
| Experimentell | Die Workflow-Kontrolle erfasst Reservierungen, Stopps und Nutzung für angeschlossene Adapter. Die synthetische Demo läuft ohne Anbieterschlüssel. Eine Anbieter-Tarifdatenbank mit Server, täglichen Aktualisierungen, Offline-Abgleich, Kosten- und Budgetbuchhaltung und einem Kostenbereich (`/workspace`) ist in Entwicklung und läuft nur, wenn sie eingerichtet ist. Der macOS-AppKit-Host und die Einbettung in die Family sind Entwicklungsstand. |
| Geplant | Ein live abgestimmter Ablauf mit KiraBridge und 4AllPass sowie belegte Nutzungsdaten für weitere Anbietertarife. |

Angebundene kostenpflichtige Workflows teilen sich ein [Projektbudget](docs/WORKFLOW-CONTROL.md#project-budget). Ein ungeklärter Versand sperrt weitere bezahlte Aufträge dieses Projekts bis zum abschließenden Beleg. Angemeldete Nutzer können eigene Aufträge geräteunabhängig freigeben.

Im aktuellen Quellstand zählt das Tageslimit eines Clients in Dollar auch die geschätzten Kosten der gerade geprüften Anfrage mit. Vorher kam eine Anfrage knapp unter dem Limit noch durch. Die Schätzung ist grob, und für parallele Anfragen wird kein Dollarbetrag reserviert. Die tatsächlichen Ausgaben können das Limit deshalb weiterhin übersteigen. Die Vorabpakete unten enthalten diese Änderung nicht. [Kostenlimits](docs/COST_LIMITS.md)

## Downloads

Die [Vorabversion 1.0.12 für den Stand `bb1d7839`](https://github.com/landjunge/TollGate/releases/tag/preview-1.0.12-bb1d7839) enthält folgende geprüfte Pakete.

- [Apple Silicon · PKG 1.0.12.1230.3](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.sha256) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.manifest.json)
- [Intel-Mac ab macOS 13 · PKG 1.0.12.1230.2](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg.sha256) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/intel-1230.2-manifest.json)
- [Debian 13 Server für amd64](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/TollGate-1.0.12-bb1d7839-debian-server-amd64.deb) · [SHA-256](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/debian-SHA256SUMS) · [Manifest](https://github.com/landjunge/TollGate/releases/download/preview-1.0.12-bb1d7839/debian-manifest.json)

**Intel-Build 1230.2 behebt den FastAPI-Startfehler.** Falls du Build 1230.1 installiert hast, beende TollGate und führe den neuen Installer aus. Der Start als normaler Benutzer mit einem getrennten Testprofil wurde geprüft.

**Apple Silicon, Build 1230.3.** Auf GitHub wurden die Paketberechtigungen und der Backend-Selbsttest mit dem enthaltenen Python als normaler Benutzer geprüft. Installation und Fensterstart auf Apple Silicon stehen aus.

Beide PKGs sind unsigniert. Die Apps sind ad hoc signiert, ohne Apple Developer ID oder Notarisierung. Sichere App und Profil getrennt, falls du eine bestehende Installation ersetzt. Lade das PKG und seine Prüfsummendatei in denselben Ordner. Führe dort den passenden Befehl für deinen Mac aus. Öffne das PKG nur bei `OK` im macOS-Installationsprogramm. Ziel ist `/Applications/TollGate.app`. Brich bei einer Sperre durch macOS ab und lass die Schutzfunktionen aktiv.

- **Apple Silicon** · `shasum -a 256 -c TollGate-1.0.12-1230.3-bb1d7839-macos-arm64.pkg.sha256`
- **Intel** · `shasum -a 256 -c TollGate-1.0.12-1230.2-bb1d7839-macos-intel.pkg.sha256`

## Installation

Die Desktop-Starter wählen dasselbe Nutzerprofil. Wenn Alt- und Family-Profil Daten enthalten, legt `TOLLGATE_HOME` den Ordner fest, der `User` enthält. Der Katalogserver benötigt einen eigenen absoluten Datenpfad. Weitere Hinweise stehen im [Prüfplan für Profile und Offline-Installation](docs/TOLLGATE-PROFILE-RELEASE.md).

Das Dashboard unterscheidet fehlende oder unlesbare Tagesdaten von einem gemessenen Nullverbrauch. Beim Katalogabgleich bleiben Preise pro Stunde und pro Stück erhalten.

Mit Python 3.11+ und der passenden [Lizenz](LICENSE) lässt sich die lokale Protect-Demo aus dem Quellordner starten:

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
./scripts/ten-minute.sh
```

Die Demo zeigt eine blockierte Werkzeugschleife und das Ergebnis im lokalen Dashboard unter `http://127.0.0.1:8787/dashboard`. Echte Anbieteraufrufe benötigen eingerichtete Konten. [Schnellstart](docs/QUICKSTART.md)

Der lokale Abrechnungsadapter meldet Richtlinien und Warnschwellen ohne neue Alarme. Änderungen der Richtlinien und Worker-Reservierungen bleiben getrennt.

## Dokumentation

[Benutzerhandbuch](docs/USER_GUIDE.md) · [Workflow-Kontrolle](docs/WORKFLOW-CONTROL.md) · [Anbieterdaten und Kosten](docs/server/README.md) · [MCP](docs/MCP.md) · [macOS-Entwicklungshost](native/macos/README.md) · [Technische und historische Referenz](docs/README-REFERENCE-20261130.de.md) · [Webseite](https://tollgate.netzwerkpunkt.de/)

## Lizenz

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, eigener privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis beziehungsweise gesonderte Lizenz des Rechteinhabers. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz; eine anwaltliche Prüfung wurde nicht durchgeführt. Frühere MIT-Rechte an historischen TollGate-Fassungen bleiben bestehen. Vorhandene Downloads und ältere Releases können noch unter ihren damaligen Bedingungen stehen; diese Änderung schreibt ihre Lizenz nicht rückwirkend um.

Produktidee und Architektur: **Daniel Filipek (landjunge)**. KI unterstützt Implementierung und Dokumentation. Die dokumentierten Prüfungen ersetzen kein unabhängiges Sicherheitsaudit; nachvollziehbare Reviews sind willkommen.

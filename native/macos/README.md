# TollGate macOS candidate / macOS-Kandidat

DE: Entwicklungsstand, keine produktive Installation oder native Fünf-App-Abnahme.
Der Host zeigt das bestehende Dashboard; bestehende Budget-, Stop-, Provider- und
Auth-Verträge bleiben maßgeblich. Er vergibt keine zusätzlichen Rechte.

Der Host reserviert einen Listener ausschließlich auf `127.0.0.1` und übergibt ihn
seinem eigenen Python-Kind über fd 0. Er lädt erst nach bestätigtem Kind-PID und
frischem Nonce. Es gibt keine Übernahme eines fremden Servers. Close verbirgt das
Fenster und erhält Backend/Zustand; Quit beendet nur das eigene Kind. Die
WK-Bridge verlangt die eigene WebView, Mainframe, aktuellen Dokument-Origin und
exakten Port. Navigation ist an denselben Origin gebunden. Aus dem Web kommen
nur `requestId` und Katalog-ID, niemals Pfad, URL, PID oder argv.

Der Startbeleg von `GET /_native/ready` enthält Start-Nonce und Kind-PID.
Der Host gleicht beides mit seinem laufenden Kind und der exakten Loopback-URL
ab. Für eine spätere Family-Anbindung sind die bestätigte TollGate-Origin und
`/dashboard?embed=1` als Hauptdokument die Anzeigegrenze. TollGate behält
die Consumer-Anmeldung. Start und Anbindung einer laufenden Instanz durch
einen anderen Host brauchen noch einen eigenen TollGate-Vertrag. Die
gebündelten Bootstrap-Aufrufe bleiben Teil des TollGate-Hosts.

Das Python-Kind hält während seiner gesamten Laufzeit eine exklusive Sperre
für den kanonischen `User/`-Ordner. Ein zweiter nativer Start mit denselben
Daten endet vor dem Dashboard mit Status 75. Der Host zeigt die Belegung des
Datenordners an. Nach Ende des Kindes gibt das Betriebssystem die Sperre frei.

Der Entwicklungsquellstand bietet einen fensterlosen Start über das geprüfte
TollGate-Executable und zwei geerbte Pipes. Ein belegter Datenordner bleibt in
der bestehenden Instanz. Der KiraBridge-Host und die sichere Anbindung einer
bereits gestarteten Instanz sind eigenständige Integrationsschritte.

Ein Familienwechsel verwendet die feste installierte KiraBridge-CLI. Das IPC
läuft außerhalb des MainActor, leert beide Pipes mit je 64 KiB Grenze und wartet
höchstens 30,5 Sekunden plus kurzer Kindbereinigung. Nur ein Versuch ist aktiv;
UNKNOWN bleibt gesperrt, ohne automatischen Retry oder neuen Brokerstart. Ein
Erfolg benötigt Exit 0, echtes JSON-Bool, passendes Ziel, genau ein sichtbares
Familienfenster und endliche positive äußere Maße. Bekannte Ablehnungen benötigen
Exit 2, Fehlercode und explizit `execution_outcome_unknown: false`. Andere oder
widersprüchliche Ergebnisse bleiben UNKNOWN. Dokumentwechsel erhalten keine
veralteten Callbacks. Das kanonische Modul 1.2.2 erhält 31 Sekunden für das native
Resultat; seine Peer-Prüfung bleibt davon getrennt.

## Voraussetzungen und Build

Der Standardaufruf verwendet die explizit gewählte Python-3.11+-Umgebung
`TOLLGATE_PYTHON` mit FastAPI, Uvicorn und Pydantic aus `pyproject.toml`.
Diese Umgebung muss auch am Zielrechner unter demselben Pfad verfügbar sein.

Für das Intel-Bundle-Layout `TOLLGATE_BUILD_PYTHON` auf den Build-Interpreter
und `TOLLGATE_BUNDLED_RUNTIME` auf eine vorbereitete, verschiebbare
x86_64-Python-3.14-Laufzeit mit Abhängigkeiten setzen. Der Eingabeordner enthält
`bin/python3.14` und wird nach `Contents/Resources/runtime` kopiert. Interne
relative Symlinks bleiben erhalten. Absolute oder herausführende Symlinks werden
abgewiesen. Der Host verwendet diesen Bundle-Pfad, wenn `runtime` vorhanden ist.
Eine fehlerhafte gebündelte Laufzeit stoppt den Start. Ohne `runtime` liest der
Host eine einzelne Auswahl aus `runtime-python.txt`: einen expliziten absoluten
Pfad oder genau `~/tollgate/.venv/bin/python`. Nur diese Home-Auswahl wird
relativ zum Benutzerverzeichnis des angemeldeten Benutzers aufgelöst.
Beliebige relative Pfade, Tilde-Erweiterungen und PATH-Suche sind ausgeschlossen.
Der Host startet die gewählte venv über ihren Pfad und erhält damit ihren Kontext,
auch wenn ihr Interpreter ein Symlink ist.

Für den Home-Modus `TOLLGATE_PYTHON='~/tollgate/.venv/bin/python'` wörtlich
übergeben und `TOLLGATE_BUILD_PYTHON` separat setzen. Der Build speichert nur
die Auswahl. Der Host prüft die Python-Voraussetzungen beim Start im Zielkonto.
Für die anderen Modi erfolgt zusätzlich die bestehende Importprüfung beim
Build. Der Builder installiert keine Abhängigkeiten.

Außerdem: ein Intel-Mac (x86_64, Ziel macOS 13+), Swift/Cocoa/WebKit und die vorhandene originale `TollGate.icns`.
Beispiel (alle Pfade müssen bereits passend vorhanden sein):

```sh
TOLLGATE_PYTHON="/path/to/existing/venv/bin/python" \
TOLLGATE_ICNS="/path/to/original/TollGate.icns" \
TOLLGATE_APP_OUT="/path/to/new-candidate/TollGate.app" \
TOLLGATE_EVIDENCE_OUT="/path/to/new-candidate/bundle-check.json" \
  native/macos/build.sh
```

Der Build verlangt saubere committed Sources, prüft den gesamten Swift-Host und
signiert den **neuen** Kandidaten ad hoc. `codesign --verify --deep --strict`
muss bestehen. Vorhandene Kandidaten und Belege werden nie ersetzt;
Applications-Ziele sind gesperrt. Der Beleg nennt Quellcommit, `source_dirty:
false`, tatsächliche Architektur, Binär-/Originalicon-Hashes, Signaturprüfung,
gewählte Python-Voraussetzungen und alle Bundle-Dateihashes. Kein Appstart,
Installer oder produktiver Schreibpfad gehört zum Build.

### Intel-Kandidat

Nach erfolgreichen Pflichtprüfungen legt der zuständige Maintainer einmalig
den Remote-Branch `build/intel-<sha>` direkt am geprüften Commit an. Für
`<sha>` die vollständige Commit-ID aus 40 Zeichen (`0–9`, `a–f`) einsetzen.
Das ist der einzige manuelle Auslöser von `intel-candidate.yml`. Der Workflow
kann so bereits vor der Aufnahme in den Standardbranch laufen.

Nur der erste Versuch des Erstellungs-Pushs darf auf `macos-15-intel` bauen.
Branchsuffix, Push-Ziel, `github.sha` und Checkout müssen übereinstimmen.
Tags, Updates, Force-Pushs und Wiederholungen sind ausgeschlossen.
Es gibt keinen zweiten Weg über `workflow_dispatch`. Den Branch dauerhaft
behalten und gegen Löschen schützen. Eine Neuanlage nach dem Löschen wäre
für GitHub wieder ein Erstellungsereignis.

Der Workflow prüft sieben dunkle Original-PNGs aus Git und die daraus mit
`iconutil` erzeugte ICNS-Datei. Nach dem Entpacken prüft er Signatur, Architektur
und alle Dateihashes. Das Actions-Artefakt enthält ZIP, `verified.json` und
`SHA256SUMS`. Nach dem Entpacken des Artefakts prüft `shasum -a 256 -c SHA256SUMS`
das innere ZIP und den Bericht. Die Ad-hoc-Signatur ist keine Notarisierung.

Der Archivprüfer akzeptiert ausschließlich die Home-Auswahl. Ein vorhandener
Eintrag `Contents/Resources/runtime` schließt das Archiv aus. Bundle-Laufzeit
und absoluter Altpfad benötigen eine getrennte Abnahme.

## EN

Development candidate only; installation and real five-app acceptance are separate.
The display host preserves existing dashboard authorization and budget/stop/provider
contracts. It reserves its own loopback listener, passes fd 0 to its exact child
and checks fresh nonce + child PID before loading. It never adopts another server.
Close hides and retains state; Quit terminates only its owned backend.

The TollGate-owned bootstrap checks the selected Python runtime with `--check`
and uses `--serve-inherited` to serve on the already bound IPv4 loopback socket
inherited as fd 0. The startup receipt from `GET /_native/ready` contains only the
per-start nonce and child PID. The parent compares both with its launch and
checks the exact URL and port while the child is still running. This loopback
receipt correlates the launch and carries no dashboard or consumer credentials.

The native child holds an exclusive lease for the canonical `User/` directory
before loading the dashboard server and throughout its lifetime. A second native
start for the same data exits with status 75 and the host displays a localised
startup message. The OS releases the lease when the child exits, even when the
empty lock file remains. This applies to the inherited native bootstrap; the
ordinary HTTP and MCP entry points keep their existing lifecycle.

### Family-owned launch (development source)

The Family host must verify the registered TollGate bundle and launch its exact
`TollGateHost` executable directly with `--family-backend <challenge>`. Use a fresh 32-character lower-case
hexadecimal challenge for this launch. The helper requires inherited stdin and
stdout pipes and opens no window. The host retains the stdin write end as a
lifetime handle. Closing it ends this child without supplying a command.
The helper gives its child just the listener on fd 0 and `/dev/null` on
fds 1 and 2. It waits for its own child after TERM and escalates if shutdown
stalls. If the helper disappears, the child has its own bounded shutdown path.

Read one newline-terminated JSON receipt of at most 1024 bytes from stdout
within 20 seconds of launching the helper. Match its `tollgate.family-backend.v1` schema,
`challenge` and `helper_pid` to the exact process started by the host.
A `ready` receipt carries `origin`, `backend_pid` and `backend_nonce` from the
helper's confirmed child on its reserved IPv4 loopback listener. Admit only the
fixed `/dashboard?embed=1` route on that exact origin. Keep the helper and
lifetime pipe open while using the view. Invalidate its origin when the helper
or confirmed backend ends. The receipt carries no consumer credentials.

An `in_use` receipt has only the schema, challenge, helper PID and status. The
helper exits 75 and supplies no address to attach to. This is a start contract
for lease-aware native runtimes. In particular, a host must account for an
already-running legacy standalone version before starting the helper. Binding
to a previously running independent instance still needs an authenticated
TollGate-owned channel. The ordinary standalone UI, authorization and frame
policy keep their existing behavior.

For a future Family host, the stable display boundary is the confirmed TollGate
loopback origin and the fixed top-level `/dashboard?embed=1` route. A
TollGate-owned launch or attachment contract would have to supply current
instance evidence for that exact origin. Host code can then retain one
origin-bound WebView for TollGate. The existing consumer-key controls and
authorization stay on that origin. The private bootstrap flags above are used by
the bundled TollGate host. Directly calling those files from another installed
product or attaching to a port discovered by scanning has no supported contract.

Native messages require the owned WebView, main frame and exact current loopback
origin/port. Navigation uses the same binding. The page supplies only request ID
and catalog ID; the native host owns all CLI arguments and its caller PID. IPC
runs off the main thread, drains both bounded pipes, permits one in-flight switch
and has a 30.5-second deadline plus short child cleanup. UNKNOWN never retries and
blocks later requests. Strict receipts require real booleans, matching target,
exit status, one visible window and finite positive outer bounds. Navigation
invalidates callbacks to the former document. Shared module 1.2.2 allows 31 seconds
for native completion, separately from peer checks.

The default build uses the explicit Python 3.11+ environment in `TOLLGATE_PYTHON`.
That environment must be available at the same path on the target machine.
For the Intel bundled layout, set `TOLLGATE_BUILD_PYTHON` and supply a prepared,
relocatable x86_64 Python 3.14 tree with dependencies through
`TOLLGATE_BUNDLED_RUNTIME`. The builder copies it to `Contents/Resources/runtime`.
The host uses `runtime/bin/python3.14` when the runtime directory is present and
rejects an invalid bundled runtime. Without that directory the host reads one
selector from `runtime-python.txt`: an explicit absolute path or exactly
`~/tollgate/.venv/bin/python`. The latter uses the current user's home directory.
The host retains the selected venv path when executing it and never searches PATH.

For home mode, pass `TOLLGATE_PYTHON='~/tollgate/.venv/bin/python'` literally
and set `TOLLGATE_BUILD_PYTHON` separately. The builder records that literal
selector. The host checks dependencies in the target account at launch. The
other two modes also check imports at build time.

Build requires clean committed source, full macOS typechecking, ad-hoc signing
and strict signature verification. It refuses existing outputs and Applications
paths, preserving older candidates. Evidence records the commit, clean source,
actual architecture, binary/icon hashes, runtime prerequisites and every bundle
file hash. Building never launches or installs the product. Linux CI skips only
the Cocoa host check; the actual Foundation Swift receipt/IPC fixture runs wherever
Swift is available. On macOS the compiler and full host check are mandatory.

### Intel candidate

Once required checks pass, the designated maintainer creates the remote
branch `build/intel-<sha>` once at the reviewed commit. Replace `<sha>` with
the full 40-character commit ID (`0–9`, `a–f`). This is the only manual trigger
for `intel-candidate.yml`. It works before the workflow reaches the default branch.

Only the first attempt of the creation push can build on `macos-15-intel`.
The branch suffix, push target, `github.sha` and checkout must match.
Tags, updates, force pushes and reruns are excluded. There is no separate
`workflow_dispatch` path. Keep the branch permanently and protect it from
deletion. GitHub would treat recreation after deletion as a new creation event.

Seven pinned dark PNGs feed `iconutil`. The required Intel ICNS SHA-256 is
`b89fb85cfa4a0e9d6dcd432307adc9ef9063513283ec32fe416035ae8de57e7b`.
The workflow checks the extracted app's signature, architecture and every
file hash. Extract the Actions artifact and run `shasum -a 256 -c SHA256SUMS`
to verify the inner ZIP and `verified.json`. The app is ad hoc signed and
has no notarization. The workflow publishes no release.

The explicit selector `TOLLGATE_PYTHON='~/tollgate/.venv/bin/python'` stays
literal in the bundle. For local use with `build.sh`, also set
`TOLLGATE_BUILD_PYTHON` to an existing Python 3.11+ build interpreter.
The host resolves the selector against the current user's home and runs
`-I -B backend_host.py --check` before backend launch. The package records
this check as pending until launch. No interpreter search or installation
occurs. The existing absolute path option remains available.

The archive verifier accepts only the Home selector. Any entry at
`Contents/Resources/runtime` disqualifies the archive. Bundled and absolute
runtimes require separate acceptance.

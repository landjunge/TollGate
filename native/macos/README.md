# TollGate macOS candidate / macOS-Kandidat

DE: Entwicklungsstand, keine produktive Installation oder native Fünf-App-Abnahme.
Der Desktop verwendet SwiftUI für Arbeitsbereich, Dashboard und Showbox. Bestehende Budget-, Stop-, Provider- und
Auth-Verträge bleiben maßgeblich. Er vergibt keine zusätzlichen Rechte.

Der Host reserviert einen Listener ausschließlich auf `127.0.0.1` und übergibt ihn
seinem eigenen Python-Kind über fd 0. Er lädt erst nach bestätigtem Kind-PID und
frischem Nonce. Es gibt keine Übernahme eines fremden Servers. Close verbirgt das
Fenster und erhält Backend/Zustand; Quit beendet nur das eigene Kind.

Die SwiftUI-Ansichten lesen die vorhandene lokale API. Der Schlüssel bleibt im
Speicher der Sitzung. Weiterleitungen sind gesperrt. Die Anzeige Server bezieht
sich auf den letzten Katalogabgleich. Der Fenstermagnet bleibt in der Mitte der
nativen Symbolleiste. Die sechs Produktschalter verwenden die vorhandene
Fenstersteuerung. Kopf und Showbox basieren auf ThreadDesk PR 189 (4a255db).
Die Browseransichten und der fensterlose Family-Start bleiben separat verfügbar.

Das Python-Kind hält während seiner gesamten Laufzeit eine exklusive Sperre
für den kanonischen `User/`-Ordner. Ein zweiter nativer Start mit denselben
Daten endet vor dem Dashboard mit Status 75. Der Host zeigt die Belegung des
Datenordners an. Nach Ende des Kindes gibt das Betriebssystem die Sperre frei.

Der Entwicklungsquellstand bietet einen fensterlosen Start über das geprüfte
TollGate-Executable und zwei geerbte Pipes. Ein belegter Datenordner bleibt in
der bestehenden Instanz. Der KiraBridge-Host und die sichere Anbindung einer
bereits gestarteten Instanz sind eigenständige Integrationsschritte.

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

Außerdem: ein Intel-Mac (x86_64, Ziel macOS 13+), Swift/SwiftUI/AppKit und die vorhandene originale `TollGate.icns`.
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

### PKG-Vorabversion

Intel entsteht ausschließlich auf dem Intel-Mac im zugewiesenen Bauzeitfenster.
Apple Silicon läuft nur über den manuellen Workflow `arm64-pkg.yml` auf dem
geprüften Hauptbranch. Der eingegebene vollständige Commit muss zu diesem
Branch passen. Der Produktcommit und sein Git-Baum sind separat festgelegt.
Branch-Pushs erzeugen keinen Installer.

Für einen Intel-Bau im sauberen Produkt-Checkout `PRODUCT_SHA`, `REVIEWED_SHA`
(Werkzeuge), `TOLLGATE_PKG_WORK` (leerer privater Ordner),
`TOLLGATE_BUNDLED_RUNTIME` und dessen geprüfte `TOLLGATE_RUNTIME_SHA256`
gemäß `release.tree_id` setzen. Die Befehle stehen im englischen Abschnitt.
Das PKG enthält nur die App und zielt auf `/Applications`. Vor einer
Veröffentlichung den Start als normaler Benutzer mit einem isolierten
Testprofil getrennt prüfen. Der Paketbau installiert nichts.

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

SwiftUI owns the desktop workspace and dashboard. Its ephemeral client rejects
redirects and keeps credentials in memory. Server status describes catalog sync.
The Family header uses native window switching and the existing desktop magnet.
The separate browser interface and headless helper retain their own contracts.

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

### PKG preview

Build Intel on the assigned native Intel Mac only. From the clean pinned
product checkout set PRODUCT_SHA, REVIEWED_SHA (tooling commit) and
TOLLGATE_PKG_WORK (fresh private folder). TOOLS is the clean packaging
checkout. Use Python 3.13. The script assembles the bundled Python 3.14 from
the archive and wheels pinned in intel-pins.json, as on Apple Silicon.

```sh
bash native/macos/intel_icon.sh "$TOLLGATE_PKG_WORK/icon"
python3.13 -IB "$TOOLS/packaging_tools/mac_preview.py"
(cd "$TOLLGATE_PKG_WORK/artifacts" && shasum -a 256 -c intel-SHA256SUMS)
```

Apple Silicon uses the manual arm64-pkg.yml workflow on reviewed main only.
Enter the full tooling commit. The separate product commit and tree are pinned
in mac_preview.py. Keep legacy Intel and ARM push workflows disabled.
The Debian server package comes from the manual debian-server.yml workflow and
packaging_tools/debian_preview.py with the wheels pinned in debian-pins.json.
Both paths verify the extracted app, all payload hashes, the root:wheel BOM,
the ad hoc signature and the bundled Python check as a non-root user.
The PKG is unsigned and unnotarized. Installation, isolated native launch
as a regular user and release approval are separate. After anonymous readback
add the exact PKG digest and URL binding to the README generator.

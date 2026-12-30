"""Native PKG preview with a clean, separately pinned product checkout."""

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tarfile
import tempfile

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / "native/macos"))
import build_candidate as builder
sys.path.insert(0, str(TOOLS / "packaging_tools"))
import mac_pkg
from verify_intel import ICON_SHA256

PRODUCT = Path.cwd().resolve()
sys.path.insert(0, str(PRODUCT / "packaging_tools"))
import release

PIN = "bb1d7839a0a78951515d893a71f89890e76d8ccb"
TREE = "e42f44b363f552dfb39264306bfa8475db244077"
RUNTIME_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
    "cpython-3.14.11%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
)
RUNTIME_SHA = "31560ea435133f1f81691492e56a84471e618ce242a835eb87e24c79c57c993c"
LOCK = TOOLS / "packaging_tools/arm-pins.json"
ARM = os.environ.get("GITHUB_ACTIONS") == "true"
ARCH = "arm64" if ARM else "x86_64"
LABEL = "arm64" if ARM else "intel"
TEMP = Path(os.environ["RUNNER_TEMP" if ARM else "TOLLGATE_PKG_WORK"]).resolve(strict=True)
APP = TEMP / "stage/TollGate.app"
PROOF = TEMP / "bundle-check.json"
OUT = TEMP / "artifacts"
VERSION = "1.0.12.1230.3"
PKG = OUT / f"TollGate-1.0.12-1230.3-bb1d7839-macos-{LABEL}.pkg"
IDENTIFIER = "de.netzwerkpunkt.tollgate.local"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def fetch(url, digest, path):
    require(not path.exists() and not path.is_symlink(), "Refusing to overwrite")
    run("curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https",
        "--retry", "3", "--max-time", "180", "-o", path, url)
    require(builder.sha(path) == digest, "Dependency hash mismatch")


def prepare(work):
    archive = work / "python.tar.gz"
    fetch(RUNTIME_URL, RUNTIME_SHA, archive)
    with tarfile.open(archive, "r:gz") as src:
        src.extractall(work, filter="data")
    root = work / "python"
    exe = root / "bin/python3.14"
    require(exe.resolve().is_relative_to(root), "Unexpected interpreter")
    run("lipo", exe, "-verify_arch", "arm64")
    wheels = work / "wheels"
    wheels.mkdir()
    lines = []
    packages = json.loads(LOCK.read_bytes())
    require(len(packages) == 20, "Incomplete wheel lock")
    for name, item in packages.items():
        url = item["url"]
        require(re.fullmatch(r"[a-zA-Z0-9._+-]+\.whl", name)
                and url.startswith("https://files.pythonhosted.org/packages/")
                and url.endswith("/" + name), "Unexpected wheel location")
        fetch(url, item["sha256"], wheels / name)
        dist, version = name.split("-")[:2]
        lines.append(f"{dist}=={version} --hash=sha256:{item['sha256']}")
    requirements = work / "requirements.txt"
    requirements.write_text("\n".join(lines) + "\n")
    pip = (exe, "-IB", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir")
    run(*pip, "install", "--no-index", "--no-deps", "--only-binary=:all:",
        "--no-compile", "--require-hashes", "--find-links", wheels, "-r", requirements)
    run(*pip, "check")
    # The pinned upstream archive records its temporary pip build directory.
    # Exclude precisely that metadata file and its matching RECORD entry.
    metadata = root / "lib/python3.14/site-packages/pip-26.3.1.dist-info"
    provenance = metadata / "direct_url.json"
    require(builder.sha(provenance) == "ce74b6a146262a63eb2049ce164a7116062c712fb763368e7409054acd499428", "Unexpected pip provenance")
    record = metadata / "RECORD"
    lines = record.read_bytes().splitlines(keepends=True)
    missing = b"pip-26.3.1.dist-info/direct_url.json,sha256=znS2oUYmKmPrIEnOFkpxFgYscS-3YzaOdAkFSs1JlCg,305"
    require(sum(line.rstrip() == missing for line in lines) == 1, "Unexpected pip RECORD")
    provenance.unlink()
    record.write_bytes(b"".join(line for line in lines if line.rstrip() != missing))
    run(*pip, "check")
    # Console scripts from pip point to a staging path. Only Python is launched.
    for p in (root / "bin").iterdir():
        if p.name not in {"python", "python3", "python3.14"}:
            require(p.is_symlink() or p.is_file(), "Unexpected runtime directory")
            p.unlink()
    for p in root.rglob("*.pyc"):
        p.unlink()
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        if p.suffix in {".so", ".dylib"} or p == exe:
            run("lipo", p, "-verify_arch", "arm64")
            deps = builder.run("otool", "-arch", "arm64", "-L", str(p)).stdout
            # otool -L also lists the library's own LC_ID_DYLIB before its imports.
            identity = builder.run("otool", "-arch", "arm64", "-D", str(p)).stdout.splitlines()[1:] if p.suffix == ".dylib" else []
            for line in deps.splitlines():
                if not line.startswith("\t"):
                    continue
                if line.strip().split(" (", 1)[0] in identity:
                    continue
                require(line.strip().startswith(("/usr/lib/", "/System/Library/",
                                                 "@rpath/", "@loader_path/", "@executable_path/")),
                        f"Non-portable dependency in {p.name}")
            run("codesign", "--force", "--sign", "-", p)
            run("codesign", "--verify", "--strict", p)
    return root


def audit(app):
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    require(info["TollGateSourceCommit"] == PIN and info["CFBundleShortVersionString"] == "1.0.12"
            and info["CFBundleIdentifier"] == "de.netzwerkpunkt.tollgate"
            and info["LSMinimumSystemVersion"] == "13.0", "Application identity mismatch")
    res = app / "Contents/Resources"
    require(builder.sha(res / "TollGate.icns") == ICON_SHA256, "Icon mismatch")
    require(builder.sha(res / "LICENSE-TollGate.txt") == builder.sha(PRODUCT / "LICENSE"), "License mismatch")
    require(builder.sha(res / "backend/backend_host.py") == builder.sha(PRODUCT / "native/macos/backend_host.py"),
            "Bootstrap mismatch")
    host = app / "Contents/MacOS/TollGateHost"
    require(builder.run("lipo", "-archs", str(host)).stdout.strip() == ARCH, "Unexpected CPU")
    require("Signature=adhoc" in builder.run("codesign", "-dv", "--verbose=4", str(app)).stderr,
            "Unexpected signature")
    report = json.loads(PROOF.read_bytes())
    expected = {"architecture": ARCH, "source_dirty": False, "source_pin": PIN,
                "codesign_verified": True, "runtime_bundled": True,
                "runtime_python": "Contents/Resources/runtime/bin/python3.14",
                "binary_sha256": builder.sha(host), "icns_sha256": ICON_SHA256}
    for key, value in expected.items():
        require(report[key] == value, f"Unexpected {key}")
    require(report["runtime_prerequisites"] == ({
        "python": "3.14.11", "dependencies": {
            "fastapi": "0.170.4", "uvicorn": "0.58.0", "pydantic": "2.14.4"}} if ARM else {
        "python": "3.14.4", "dependencies": {
            "fastapi": "0.168.4", "uvicorn": "0.58.0", "pydantic": "2.14.4"}}),
        "Runtime contract mismatch")
    tree = release.tree_id(app)
    release.verify_mac(app, tree)
    files = []
    links = {}
    markers = {os.environ[k] for k in ("GITHUB_WORKSPACE", "RUNNER_TEMP", "RUNNER_WORKSPACE") if os.getenv(k)}
    markers.update({str(TEMP), str(PRODUCT), str(TOOLS), "-----BEGIN PRIVATE KEY-----",
                    "-----BEGIN OPENSSH PRIVATE KEY-----"})
    banned = [s.encode(enc) for s in markers for enc in ("utf-8", "utf-16le", "utf-16be")]
    for p in sorted(app.rglob("*")):
        name = str(p.relative_to(app))
        if p.is_symlink():
            links[name] = str(p.readlink())
        if p.is_file():
            require(p.name not in {".env", ".DS_Store", "direct_url.json"}
                    and p.suffix not in {".pyc", ".p12", ".key", ".sqlite", ".sqlite3", ".db"},
                    "Unexpected bundle file: " + name)
            data = p.read_bytes()
            require(not any(b in data for b in banned), "Build path or private material: " + name)
            if not p.is_relative_to(res / "runtime"):
                require(all(s not in data for s in (b"/Users/", b"/home/", b"/var/folders/")),
                        "Local path in product: " + name)
            files.append({"path": name, "sha256": hashlib.sha256(data).hexdigest()})
    require(files == report["files"], "Bundle files differ from original evidence")
    return dict(expected, files=files, links=links, tree_id=tree,
                runtime_prerequisites=report["runtime_prerequisites"])


def main():
    require(sys.platform == "darwin" and os.uname().machine == ARCH and os.geteuid() != 0,
            "Native Intel locally or native Apple Silicon on Actions, never root")
    if ARM:
        require(os.environ["GITHUB_REF"] == "refs/heads/main"
                and os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
                and os.environ["GITHUB_SHA"] == os.environ["REVIEWED_SHA"], "Unexpected workflow")
    else:
        require(builder.run("sysctl", "-n", "machdep.cpu.vendor").stdout.strip() == "GenuineIntel",
                "Intel hardware required")
    require(os.environ["PRODUCT_SHA"] == PIN and builder.clean_source(PRODUCT) == PIN
            and builder.run("git", "rev-parse", "HEAD^{tree}").stdout.strip() == TREE
            and builder.clean_source(TOOLS) == os.environ["REVIEWED_SHA"], "Source identity mismatch")
    require(not OUT.exists() and not APP.parent.exists(), "Use a fresh staging directory")
    with tempfile.TemporaryDirectory(dir=TEMP) as folder:
        if ARM:
            runtime = prepare(Path(folder))
        else:
            runtime = Path(os.environ["TOLLGATE_BUNDLED_RUNTIME"]).resolve(strict=True)
            require(release.tree_id(runtime) == os.environ["TOLLGATE_RUNTIME_SHA256"],
                    "Expected the reviewed self-contained runtime")
        os.environ.update(TOLLGATE_BUNDLED_RUNTIME=str(runtime), TOLLGATE_APP_OUT=str(APP),
                          TOLLGATE_EVIDENCE_OUT=str(PROOF), TOLLGATE_ICNS=str(TEMP / "icon/TollGate.icns"))
        builder.main(source_root=PRODUCT, architecture=ARCH)
    audit(APP)
    OUT.mkdir()
    mac_pkg.build(APP, PKG, IDENTIFIER, VERSION)
    with tempfile.TemporaryDirectory(dir=TEMP) as folder:
        restored = mac_pkg.verify(PKG, Path(folder) / "expanded", APP, IDENTIFIER, VERSION,
                                  "de.netzwerkpunkt.tollgate", ARCH)
        result = audit(restored)
    require(builder.clean_source(PRODUCT) == PIN and builder.clean_source(TOOLS) == os.environ["REVIEWED_SHA"],
            "Checkout changed")
    result.update(source_tree=TREE, packaging_sha=os.environ["REVIEWED_SHA"],
                  installer_id=IDENTIFIER, installer_version=VERSION, package=PKG.name,
                  sha256=builder.sha(PKG), size=PKG.stat().st_size, bom_verified=True,
                  runtime_check_uid=os.geteuid(), installer_signed=False,
                  signature="ad hoc", notarized=False, gui_started=False, installed=False)
    if ARM:
        result.update(workflow_run=os.environ["GITHUB_RUN_ID"], runtime_url=RUNTIME_URL,
                      runtime_sha256=RUNTIME_SHA, wheels=json.loads(LOCK.read_bytes()))
    else:
        result.update(runtime_tree=os.environ["TOLLGATE_RUNTIME_SHA256"])
    (OUT / f"{LABEL}-manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    (OUT / f"{LABEL}-SHA256SUMS").write_text(f"{result['sha256']}  {PKG.name}\n")
    print("Verified", PKG.name, result["sha256"], len(result["files"]), "files")


if __name__ == "__main__":
    main()

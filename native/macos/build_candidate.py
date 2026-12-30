"""Build a new, signed local candidate; never install, start or replace an app."""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLED_PYTHON = Path("runtime/bin/python3.14")
HOME_RUNTIME = "~/tollgate/.venv/bin/python"


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def output_paths(out: Path, evidence: Path):
    # Check resolved parents too; a symlink must not turn a build into installation.
    for path in (out, evidence):
        resolved = path.resolve()
        if any(
            resolved.is_relative_to(base)
            for base in (Path("/Applications"), Path.home() / "Applications")
        ):
            raise ValueError("Production Applications paths are not candidate output")
        if path.exists() or path.is_symlink():
            raise ValueError(f"Refusing to replace existing candidate/evidence: {path}")
    if out.suffix != ".app" or evidence.is_relative_to(out):
        raise ValueError("Expected a new .app and separate evidence file")


def clean_source(root=ROOT):
    if run("git", "status", "--porcelain", "--untracked-files=normal", cwd=root).stdout:
        raise ValueError(
            "Commit the reviewed sources before building (dirty source refused)"
        )
    return run("git", "rev-parse", "HEAD", cwd=root).stdout.strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage_runtime(
    resources: Path, bundled_source: Path | None, external: str | None
) -> Path | None:
    if bundled_source is not None:
        source = bundled_source.resolve(strict=True)
        if not source.is_dir():
            raise ValueError(
                "TOLLGATE_BUNDLED_RUNTIME must be a prepared runtime directory"
            )
        # Preserve internal relative links. Absolute or escaping links would
        # turn a moved bundle into a reference back to the build machine.
        for path in source.rglob("*"):
            if path.is_symlink() and (
                path.readlink().is_absolute()
                or not path.resolve(strict=True).is_relative_to(source)
            ):
                raise ValueError(f"Runtime symlink must stay inside the bundle: {path}")
        shutil.copytree(source, resources / BUNDLED_PYTHON.parts[0], symlinks=True)
        runtime = resources / BUNDLED_PYTHON
    else:
        selected = (external or "").strip()
        marker = resources / "runtime-python.txt"
        if selected == HOME_RUNTIME:
            marker.write_text(HOME_RUNTIME + "\n")
            return None  # The target user's Host checks this venv at launch.
        if not selected.startswith("/") or any(char in selected for char in "\r\n\0"):
            raise ValueError(
                f"TOLLGATE_PYTHON must be an absolute path or {HOME_RUNTIME}"
            )
        runtime = Path(selected)
    if not runtime.is_file() or not os.access(runtime, os.X_OK):
        raise ValueError(f"Expected an executable Python interpreter: {runtime}")
    if bundled_source is None:
        (resources / "runtime-python.txt").write_text(str(runtime) + "\n")
    return runtime


def portable_appbar(directory):
    # Keep upstream asset provenance and hashes, excluding local checkout names.
    manifest = directory / "networkpunkt-appbar-assets.json"
    checksums = directory / "networkpunkt-appbar-SHA256SUMS"
    old = sha(manifest) + "  " + manifest.name
    lines = checksums.read_text().splitlines()
    if lines.count(old) != 1:
        raise ValueError("Unexpected appbar manifest checksum")
    data = json.loads(manifest.read_text())
    for item in data["files"]:
        item.pop("originalLocalRepository", None)
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    lines[lines.index(old)] = sha(manifest) + "  " + manifest.name
    checksums.write_text("\n".join(lines) + "\n")


def check_portable_paths(app):
    paths = {"/Users/", "/home/", "/private/var/folders/", "/var/folders/", str(ROOT)}
    for name in (
        "RUNNER_TEMP",
        "RUNNER_WORKSPACE",
        "GITHUB_WORKSPACE",
        "RUNNER_TOOL_CACHE",
    ):
        if value := os.environ.get(name):
            paths.add(value)
    forbidden = [
        p.encode(encoding)
        for p in paths
        for encoding in ("utf-8", "utf-16le", "utf-16be")
    ]
    for path in app.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unexpected bundle symlink")
        if path.is_file():
            content = path.read_bytes()
            if any(marker in content for marker in forbidden):
                raise ValueError(f"Local path in {path.relative_to(app)}")


def runtime_contract(runtime: Path | None, native: Path):
    if runtime is None:
        return {"check": "required_at_launch", "minimum_python": "3.11"}
    return json.loads(
        run(str(runtime), "-I", "-B", str(native / "backend_host.py"), "--check").stdout
    )


def main(*, source_root=ROOT, architecture="x86_64"):
    if architecture not in ("arm64", "x86_64"):
        raise ValueError("Unsupported target architecture")
    if os.uname().machine != architecture or (architecture == "arm64") != (os.getenv("GITHUB_ACTIONS") == "true"):
        raise ValueError("Native Intel locally or native ARM on GitHub Actions only")
    if architecture == "arm64" and not os.environ.get("TOLLGATE_BUNDLED_RUNTIME"):
        raise ValueError("Apple Silicon requires a native build with a bundled runtime")
    if sys.version_info < (3, 11):  # noqa: UP036 - separate external build interpreter
        raise SystemExit("Build requires Python 3.11+; set TOLLGATE_BUILD_PYTHON")
    native = source_root / "native/macos"
    out = Path(
        os.environ.get("TOLLGATE_APP_OUT", str(native / "build/candidate/TollGate.app"))
    ).absolute()
    evidence = Path(
        os.environ.get("TOLLGATE_EVIDENCE_OUT", str(out.parent / "bundle-check.json"))
    ).absolute()
    output_paths(out, evidence)
    pin = clean_source(source_root)
    if sys.platform != "darwin":
        raise ValueError("Native macOS build required")
    bundled = os.environ.get("TOLLGATE_BUNDLED_RUNTIME")
    external = os.environ.get("TOLLGATE_PYTHON")
    icon = Path(os.environ["TOLLGATE_ICNS"]).absolute()
    if not icon.is_file() or icon.read_bytes()[:4] != b"icns":
        raise ValueError("An existing original ICNS is required")
    original_icon_sha = sha(icon)
    original_license_sha = sha(source_root / "LICENSE")
    source_files = (
        "FamilySwitch.swift",
        "FamilyShell.swift",
        "FamilyWindowMagnet.swift",
        "NativeBackend.swift",
        "Showbox.swift",
        "Desk.swift",
        "Workspace.swift",
        "main.swift",
    )
    with tempfile.TemporaryDirectory(prefix="tollgate-candidate-") as temporary:
        app = Path(temporary) / "TollGate.app"
        macos, resources = app / "Contents/MacOS", app / "Contents/Resources"
        macos.mkdir(parents=True)
        resources.mkdir()
        runtime = stage_runtime(
            resources,
            Path(bundled) if bundled else None,
            external,
        )
        if bundled:
            run("lipo", str(runtime), "-verify_arch", architecture)
        selector = (
            HOME_RUNTIME
            if runtime is None
            else str(runtime.relative_to(app) if bundled else runtime)
        )
        prerequisites = runtime_contract(runtime, native)
        target = ["-target", f"{architecture}-apple-macos13.0"]
        run("swiftc", *target, "-whole-module-optimization", "-typecheck", *source_files, cwd=native)
        run(
            "swiftc",
            *target,
            "-O",
            "-whole-module-optimization",
            *source_files,
            "-o",
            str(macos / "TollGateHost"),
            cwd=native,
        )
        shutil.copy2(native / "Info.plist", app / "Contents/Info.plist")
        shutil.copy2(native / "KirOS.png", resources / "KirOS.png")
        assets = source_root / "src/tollgate/static/np"
        header = resources / "ProductHeader"
        header.mkdir()
        for image in [native / "KirOS.png", *assets.glob("np-appbar-*-dark-256.png")]:
            shutil.copy2(image, header)
        showbox = resources / "Showbox"
        showbox.mkdir()
        for file in [*assets.glob("*.mjs"), assets / "family-news.json"]:
            shutil.copy2(file, showbox)
        shutil.copy2(native / "Help.json", showbox / "tollgate.json")
        shutil.copy2(icon, resources / "TollGate.icns")
        shutil.copy2(source_root / "LICENSE", resources / "LICENSE-TollGate.txt")
        shutil.copytree(
            source_root / "src/tollgate",
            resources / "backend/src/tollgate",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        if runtime is None or bundled:
            portable_appbar(resources / "backend/src/tollgate/static/np")
        shutil.copy2(native / "backend_host.py", resources / "backend/backend_host.py")
        shutil.copy2(source_root / "LICENSE", resources / "LICENSE")
        (resources / "runtime-prerequisite.json").write_text(
            json.dumps(prerequisites, indent=2) + "\n"
        )
        with (app / "Contents/Info.plist").open("rb") as source:
            info = plistlib.load(source)
            assert info["CFBundleIconFile"] == "TollGate.icns"
        info["TollGateSourceCommit"] = pin
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        run("codesign", "--force", "--sign", "-", str(app))
        verified = run(
            "codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)
        )
        signature = run("codesign", "-dv", "--verbose=4", str(app))
        if clean_source(source_root) != pin:
            raise ValueError("Source changed while building")
        output_paths(out, evidence)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.mkdir()  # atomic exclusive claim; never rm/move over an existing bundle
        for child in app.iterdir():
            shutil.copytree(child, out / child.name, symlinks=True)
        run("codesign", "--verify", "--deep", "--strict", "--verbose=2", str(out))
        if sha(out / "Contents/Resources/TollGate.icns") != original_icon_sha:
            raise ValueError("Original ICNS changed during build")
        if sha(out / "Contents/Resources/LICENSE-TollGate.txt") != original_license_sha:
            raise ValueError("Product LICENSE changed during build")
        if runtime is None:
            check_portable_paths(out)
        result = {
            "kind": "local-macos-candidate",
            "source_pin": pin,
            "source_dirty": False,
            "installed": False,
            "gui_started": False,
            "app": str(out),
            "bundle_id": "de.netzwerkpunkt.tollgate",
            "architecture": run(
                "lipo", "-archs", str(out / "Contents/MacOS/TollGateHost")
            ).stdout.strip(),
            "binary_sha256": sha(out / "Contents/MacOS/TollGateHost"),
            "icns_sha256": original_icon_sha,
            "original_icns": str(icon),
            "product_license_path": "Contents/Resources/LICENSE-TollGate.txt",
            "product_license_sha256": original_license_sha,
            "codesign_verified": True,
            "codesign_verify": verified.stderr,
            "codesign_display": signature.stderr,
            "runtime_bundled": bool(bundled),
            "runtime_python": selector,
            "runtime_prerequisites": prerequisites,
            "files": [
                {"path": str(p.relative_to(out)), "sha256": sha(p)}
                for p in sorted(out.rglob("*"))
                if p.is_file()
            ],
        }
        evidence.parent.mkdir(parents=True, exist_ok=True)
        with evidence.open("x") as target:
            json.dump(result, target, indent=2)
            target.write("\n")
        print(
            json.dumps(
                {
                    "candidate": str(out),
                    "evidence": str(evidence),
                    "source_pin": pin,
                    "source_dirty": False,
                    "codesign_verified": True,
                }
            )
        )


if __name__ == "__main__":
    main()

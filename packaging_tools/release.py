"""Offline release primitives. No service control, data migration or implicit targets."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree_id(root: Path) -> str:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a release directory")
    entries = []
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            value = "link:" + os.readlink(p)
        elif p.is_dir():
            value = "directory"
        elif p.is_file():
            value = digest(p)
        else:
            raise ValueError("Unexpected release entry")
        entries.append((str(p.relative_to(root)), p.lstat().st_mode, value))
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def _run(*args):
    if os.geteuid() == 0:
        raise PermissionError("Run as the target user")
    subprocess.run(
        args,
        check=True,
        env={"PATH": "/usr/bin:/bin", "PIP_CONFIG_FILE": os.devnull},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stage_debian(base: Path, wheels: Path, pins: dict[str, str], python: Path) -> Path:
    """Trusted, complete filename→SHA256 manifest from the release. Never reuse live deps."""
    if not base.is_absolute() or base.is_symlink() or not python.is_absolute():
        raise ValueError("Absolute release paths required")
    if not any(n.startswith("tollgate-") for n in pins):
        raise ValueError("Missing TollGate wheel")
    files = []
    for name, sha in sorted(pins.items()):
        p = wheels / name
        if (
            not re.fullmatch(r"[a-zA-Z0-9._+-]+\.whl", name)
            or p.is_symlink()
            or digest(p) != sha
        ):
            raise ValueError("Invalid offline wheel manifest")
        files.append(p.absolute())
    _run(python, "-IB", "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 13))")
    key = hashlib.sha256(
        json.dumps([pins, digest(python)], sort_keys=True).encode()
    ).hexdigest()
    base.mkdir(mode=0o700, exist_ok=True)
    releases = base / "releases"
    if releases.is_symlink():
        raise ValueError("Unexpected release alias")
    releases.mkdir(mode=0o700, exist_ok=True)
    target = releases / key
    if target.is_symlink():
        raise ValueError("Unexpected target alias")
    venv = target / "venv"
    exe = venv / "bin/python"
    receipt = target / "verified.sha256"
    if target.exists():
        if (
            receipt.is_symlink()
            or not receipt.is_file()
            or receipt.read_text() != tree_id(venv)
        ):
            raise ValueError("Incomplete or changed release. Retain for inspection.")
    else:
        # venv shebangs embed absolute paths. Never rename a staged venv.
        target.mkdir(mode=0o700)
        _run(python, "-IB", "-m", "venv", "--copies", venv)
        _run(
            exe,
            "-IB",
            "-m",
            "pip",
            "--isolated",
            "--no-cache-dir",
            "install",
            "--no-index",
            "--no-deps",
            "--no-compile",
            "--only-binary=:all:",
            *files,
        )
    _run(exe, "-IB", "-m", "pip", "--isolated", "check")
    _run(
        exe,
        "-IB",
        "-c",
        "import tollgate.providerdb.server,tollgate.hausmeister,"
        "tollgate.providerdb.backup,tollgate.mcp",
    )
    if not receipt.exists():
        receipt.write_text(tree_id(venv))
    return target


def switch_debian(base: Path, target: Path, expected: Path | None, approved_sha: str):
    """Atomic install, update or rollback to a separately verified release, under exclusive maintenance."""
    current = base / "current"
    releases = base / "releases"
    if base.is_symlink() or releases.is_symlink() or target.parent != releases:
        raise ValueError("Release outside installation")
    if target.name in (".", "..") or tree_id(target) != approved_sha:
        raise ValueError("Release changed")
    if not os.access(target / "venv/bin/python", os.X_OK):
        raise ValueError("Missing runtime")
    if current.is_symlink():
        old = current.resolve(strict=True)
        if (
            old.parent != releases.resolve()
            or expected is None
            or old != expected.resolve(strict=True)
        ):
            raise ValueError("Unexpected current release")
        if old == target.resolve():
            return
    elif current.exists() or expected is not None:
        raise ValueError("Missing or unmanaged current release")
    link = base / (".current-" + uuid.uuid4().hex)
    link.symlink_to(target.relative_to(base))
    try:
        link.replace(current)
    finally:
        link.unlink(missing_ok=True)


def mac_agent(plist: dict, installed: Path) -> dict:
    """Preserve existing URL/token checks, redirect policy and schedule. No second agent."""
    args = plist["ProgramArguments"]
    if (
        plist.get("Label") != "local.tollgate.catalog-sync"
        or len(args) != 4
        or args[1:3] != ["-IB", "-c"]
        or "sync_once" not in args[3]
    ):
        raise ValueError("Unrecognised agent. Review before changing it.")
    resources = installed / "Contents/Resources"
    src = resources / "backend/src"
    prefix = f"import sys; sys.path.insert(0, {str(src)!r})\n"
    command = args[3] if args[3].startswith(prefix) else prefix + args[3]
    return {
        **plist,
        "ProgramArguments": [
            str(resources / "runtime/bin/python3.14"),
            "-IB",
            "-c",
            command,
        ],
    }


def verify_mac(app: Path, approved_sha: str, legacy: tuple[str, str] | None = None):
    if tree_id(app) != approved_sha:
        raise ValueError("Unapproved application")
    resources = app / "Contents/Resources"
    runtime = resources / "runtime/bin/python3.14"
    host = resources / "backend/backend_host.py"
    marker = resources / "runtime-python.txt"
    if legacy is not None:
        # Only an explicitly approved rollback may reuse the former external venv.
        if (
            resources / "runtime"
        ).exists() or marker.read_text().strip() != "~/tollgate/.venv/bin/python":
            raise ValueError("Unexpected legacy runtime")
        venv = Path.home() / "tollgate/.venv"
        runtime = venv / "bin/python"
        if (tree_id(venv), digest(runtime)) != legacy:
            raise ValueError("Legacy runtime changed")
    elif marker.exists():
        raise ValueError("Self-contained release required")
    if not runtime.is_file() or not os.access(runtime, os.X_OK) or not host.is_file():
        raise ValueError("Missing Mac runtime or dependency check")
    for p in app.rglob("*"):
        if p.is_symlink() and (
            p.readlink().is_absolute()
            or not p.resolve(strict=True).is_relative_to(app.resolve())
        ):
            raise ValueError("External bundle dependency")
    _run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
    _run(runtime, "-IB", host, "--check")


def switch_mac(
    applications: Path,
    staged: Path,
    approved_sha: str,
    expected_sha: str | None,
    *,
    legacy_rollback: tuple[str, str] | None = None,
):
    """An atomic exchange retains the previous bundle at staged for a reverse exchange."""
    live = applications / "TollGate.app"
    if (
        applications.is_symlink()
        or staged.parent != applications
        or staged == live
        or not staged.name.startswith(".TollGate-")
    ):
        raise ValueError("Expected a staged sibling on the same volume")
    if live.is_symlink():
        raise ValueError("Refusing an application alias")
    actual = tree_id(live) if live.exists() else None
    if actual != expected_sha:
        raise ValueError("Unexpected installed application")
    if actual == approved_sha:
        verify_mac(live, approved_sha, legacy_rollback)
        return
    if legacy_rollback and actual is None:
        raise ValueError("No current installation to roll back")
    verify_mac(staged, approved_sha, legacy_rollback)
    if actual is None:
        staged.rename(live)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        result = libc.renamex_np(
            os.fsencode(live), os.fsencode(staged), 2
        )  # RENAME_SWAP
    elif sys.platform == "linux":
        result = libc.renameat2(-100, os.fsencode(live), -100, os.fsencode(staged), 2)
    else:
        raise OSError("Atomic directory exchange unavailable")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))

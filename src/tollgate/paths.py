"""Tollgate data paths — portable / USB-friendly, no machine-local hardcoding.

Layout options
--------------
1. Env (any machine)::

     TOLLGATE_HOME=/path/to/data   # contains User/Key.txt, keys_app.json, …

2. Portable / USB (repo on stick)::

     /Volumes/STICK/tollgate/          # code (+ optional .venv)
     /Volumes/STICK/WS-tollgate/       # data sibling (preferred if present)
       User/Key.txt
     # or colocated:
     /Volumes/STICK/tollgate/User/Key.txt

3. Desk (default when not portable)::

     Family application data/TollGate/User (existing ~/.tollgate is preserved)

Detection
---------
Portable if any of:
  - TOLLGATE_PORTABLE=1|true|yes
  - code root under /Volumes, /media, /run/media, /mnt
  - sibling WS-tollgate exists
  - colocated User/ next to repo
"""

from __future__ import annotations

import os

from tollgate.family_paths import internal_dir, work_dir
from pathlib import Path

DEFAULT_WS_NAME = "WS-tollgate"
USB_PREFIXES = ("/Volumes/", "/media/", "/run/media/", "/mnt/")


def project_root() -> Path:
    """Package / install root (…/tollgate)."""
    # src/tollgate/paths.py → parents[2] = repo root when editable
    return Path(__file__).resolve().parents[2]


def is_usb_path(path: Path | None = None) -> bool:
    """True if path sits on a typical removable mount."""
    base = Path(path) if path is not None else project_root()
    try:
        s = str(base.resolve())
    except OSError:
        s = str(base)
    # normalize for case-insensitive macOS volumes
    low = s.replace("\\", "/")
    return any(low.startswith(p) or low.startswith(p.rstrip("/")) for p in USB_PREFIXES)


def is_portable_mode(root: Path | None = None) -> bool:
    """
    Explicit env, USB mount, or colocated User/ under the repo.

    Note: a sibling WS-tollgate on a normal home disk does *not* alone
    force portable mode (avoids hijacking desk installs).
    """
    flag = (os.environ.get("TOLLGATE_PORTABLE") or "").strip().lower()
    if flag in ("1", "true", "yes", "on", "usb"):
        return True
    if flag in ("0", "false", "no", "off"):
        return False
    hub = Path(root) if root is not None else project_root()
    if is_usb_path(hub):
        return True
    # intentional single-folder portable: secrets next to code
    if (hub / "User").is_dir():
        return True
    # data already pointed at a removable mount
    for env in ("TOLLGATE_HOME", "GNOM_WS"):
        v = (os.environ.get(env) or "").strip()
        if not v:
            continue
        try:
            if is_usb_path(Path(v).expanduser()):
                return True
        except OSError:
            continue
    return False


def portable_data_candidates(root: Path | None = None) -> list[Path]:
    """Ordered candidates when running portable / USB."""
    hub = Path(root) if root is not None else project_root()
    return [
        hub.parent / DEFAULT_WS_NAME,  # sibling WS-tollgate (keeps secrets off code tree)
        hub,  # colocated: tollgate/User/
        hub / "data",
    ]


def resolve_portable_home(root: Path | None = None) -> Path:
    """
    Pick data root for portable mode.

    Prefer existing sibling WS-tollgate or colocated User/, else create sibling WS.
    """
    hub = Path(root) if root is not None else project_root()
    for cand in portable_data_candidates(hub):
        if (cand / "User").is_dir() or (cand / "User" / "Key.txt").is_file():
            return cand.resolve()
    for cand in portable_data_candidates(hub):
        if cand.is_dir() and cand != hub:
            return cand.resolve()
    # default portable: sibling WS next to repo (works when stick is writable)
    sibling = (hub.parent / DEFAULT_WS_NAME).resolve()
    try:
        sibling.mkdir(parents=True, exist_ok=True)
        return sibling
    except OSError:
        # read-only stick root — fall back to colocated under repo
        return hub.resolve()


def _profile(root: Path) -> Path:
    """Reject broken aliases and wrong directory levels without creating anything."""
    for folder in (root, root / "User"):
        if folder.is_symlink() or folder.exists():
            if not folder.is_dir():
                raise ValueError("Invalid TollGate profile directory or broken link")
    root = root.resolve()
    if any((root / name).exists() for name in ("provider.db", "auth.db", "accounting.db")):
        raise ValueError("Expected the profile parent of User, not a database directory")
    if (root / "User" / "auth.db").exists():
        raise ValueError("Server directory cannot be a personal profile")
    return root


def _occupied(root: Path) -> bool:
    user = root / "User"
    return user.is_dir() and any(item.name != ".DS_Store" for item in user.iterdir())


def data_home() -> Path:
    """Explicit, portable, then an unambiguous desktop profile. Never move data."""
    for env in ("TOLLGATE_HOME", "GNOM_WS"):
        value = os.environ.get(env, "").strip()
        if value:
            return _profile(Path(value).expanduser())
    if is_portable_mode():
        return _profile(resolve_portable_home())
    legacy = _profile(Path.home() / ".tollgate")
    family = _profile(internal_dir(Path.home()))
    if _occupied(family):
        if _occupied(legacy) and (legacy / "User").resolve() != (family / "User").resolve():
            raise ValueError("Two TollGate profiles found. Select TOLLGATE_HOME explicitly.")
        return family
    return legacy if legacy.is_dir() else family


def user_dir(root: Path | None = None) -> Path:
    """User secrets dir: <data_home>/User"""
    if root is not None:
        return (Path(root) / "User").resolve()
    return (data_home() / "User").resolve()


def personal_workspace(root: Path | None = None) -> Path:
    return work_dir() if root is None else Path(root).resolve()


def pin_data_home_env() -> Path:
    """
    Ensure TOLLGATE_HOME is set for child processes / MCP / logging.

    Does not override an already-set TOLLGATE_HOME or GNOM_WS.
    """
    home = data_home()
    if not (os.environ.get("TOLLGATE_HOME") or "").strip():
        # If only GNOM_WS is set, leave it; still export TOLLGATE_HOME for clarity
        if (os.environ.get("GNOM_WS") or "").strip():
            os.environ.setdefault("TOLLGATE_HOME", os.environ["GNOM_WS"])
        else:
            os.environ["TOLLGATE_HOME"] = str(home)
    return home


def path_snapshot() -> dict[str, object]:
    """For /v1/health — no secrets, useful on USB desk."""
    home = data_home()
    return {
        "project_root": str(project_root()),
        "data_home": str(home),
        "user_dir": str(user_dir()),
        "portable": is_portable_mode(),
        "usb": is_usb_path(project_root()) or is_usb_path(home),
        "tollgate_home_env": bool((os.environ.get("TOLLGATE_HOME") or "").strip()),
        "gnom_ws_env": bool((os.environ.get("GNOM_WS") or "").strip()),
    }

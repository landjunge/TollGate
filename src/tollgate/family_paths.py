"""Family storage defaults. Never move an existing profile on startup."""
import os
import sys
from pathlib import Path


def internal_dir(home: Path) -> Path:
    if sys.platform == "darwin":
        parent = home / "Library/Application Support"
    elif sys.platform == "win32":
        parent = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
    else:
        parent = Path(os.environ.get("XDG_DATA_HOME", ""))
        if not parent.is_absolute():
            parent = home / ".local/share"
    return parent / "KiraBridge Family" / "TollGate"


def documents_root() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                value = os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0])
                if Path(value).is_absolute():
                    return Path(value)
        except (ImportError, OSError):
            pass
    elif sys.platform.startswith("linux"):
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        try:
            for line in (config / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
                if line.startswith('XDG_DOCUMENTS_DIR="') and line.endswith('"'):
                    value = line.split('"')[1]
                    if value.startswith("$HOME/"):
                        value = str(home) + value[5:]
                    if Path(value).is_absolute() and Path(value) != home:
                        return Path(value)
        except (OSError, UnicodeError):
            pass
    return home / "Documents"


def work_dir() -> Path:
    return documents_root() / "KiraBridge Family" / "TollGate"

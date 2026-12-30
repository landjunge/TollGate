"""Build a scriptless component PKG from a private copy and inspect the final BOM."""

import hashlib
import os
from pathlib import Path
import plistlib
import stat
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return subprocess.check_output(args, text=True)


def inventory(app):
    require(app.is_dir() and not app.is_symlink() and app.suffix == ".app", "Expected app")
    result = {}
    for path in [app, *app.rglob("*")]:
        key = "./" + path.relative_to(app.parent).as_posix()
        info = path.lstat()
        mode = info.st_mode
        require(not any(c in key for c in "\r\n\t"), "Invalid payload path")
        require(path.name not in {".env", ".DS_Store"}
                and path.suffix.lower() not in {".key", ".p12", ".sqlite", ".sqlite3", ".db"},
                "Private or local file in app")
        if stat.S_ISLNK(mode):
            target = path.readlink()
            require(not target.is_absolute() and path.resolve(strict=True).is_relative_to(app.resolve()),
                    "External bundle link")
            result[key] = ("120755", str(target))
        elif stat.S_ISDIR(mode):
            result[key] = ("40755", "")
        else:
            require(stat.S_ISREG(mode) and info.st_nlink == 1 and not mode & 0o7000,
                    "Unexpected bundle file")
            require(not mode & 0o111 or mode & 0o100, "Unexpected executable")
            with path.open("rb") as stream:
                result[key] = ("100755" if mode & 0o100 else "100644",
                               hashlib.file_digest(stream, "sha256").hexdigest())
    return result


def check_bom(rows, expected):
    remaining = {".": "40755", **{k: v[0] for k, v in expected.items()}}
    for row in rows.splitlines():
        name, mode, owner, *_ = row.split("\t")
        require(owner == "0/0" and remaining.pop(name, None) == mode,
                "Unexpected ownership, permissions or path in BOM: " + name)
    require(not remaining, "Incomplete BOM")


def check_info(info, identifier, version, app, bundle_id):
    require(info.tag == "pkg-info" and info.get("identifier") == identifier
            and info.get("version") == version and info.get("install-location") == "/Applications"
            and info.get("relocatable") == "false" and info.find("scripts") is None
            and info.find("relocate/bundle") is None, "Incorrect installer contract")
    bundles = info.findall("bundle")
    require(len(bundles) == 1 and bundles[0].get("path") == "./" + app.name
            and bundles[0].get("id") == bundle_id, "Expected one fixed bundle")
    for section in ("upgrade-bundle", "strict-identifier"):
        require(info.find(section + "/bundle").get("id") == bundle_id, section)


def verify(pkg, folder, app, identifier, version, bundle_id, arch):
    require(pkg.is_file() and not pkg.is_symlink() and pkg.suffix == ".pkg", "Expected PKG")
    require(os.geteuid() != 0, "Test as an ordinary user")
    expected = inventory(app)
    run("/usr/sbin/pkgutil", "--expand-full", pkg, folder)
    require({p.name for p in folder.iterdir()} == {"Bom", "PackageInfo", "Payload"},
            "Unexpected installer components")
    check_info(ET.parse(folder / "PackageInfo").getroot(), identifier, version, app, bundle_id)
    check_bom(run("/usr/bin/lsbom", folder / "Bom"), expected)
    restored = folder / "Payload" / app.name
    require(list(restored.parent.iterdir()) == [restored] and inventory(restored) == expected,
            "PKG payload differs from application")
    info = plistlib.loads((restored / "Contents/Info.plist").read_bytes())
    require(info["CFBundleIdentifier"] == bundle_id, "Wrong bundle identifier")
    exe = restored / "Contents/MacOS" / info["CFBundleExecutable"]
    require(exe.parent == restored / "Contents/MacOS" and os.access(exe, os.X_OK)
            and run("/usr/bin/lipo", "-archs", exe).strip() == arch, "Wrong executable")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", restored)
    return restored


def build(app, pkg, identifier, version, signing_identity=None):
    require(os.geteuid() != 0 and not os.path.lexists(pkg) and pkg.suffix == ".pkg",
            "Use an ordinary user and a fresh PKG path")
    expected = inventory(app)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        root.chmod(0o755)
        staged = root / app.name
        run("/usr/bin/ditto", "--noextattr", "--noacl", app, staged)
        require(inventory(staged) == expected, "Payload changed during staging")
        # Never chmod the input, link targets or an installed application.
        for key, (mode, _) in expected.items():
            if mode != "120755":
                (root / key).chmod(int(mode, 8) & 0o777)
        run("/usr/bin/codesign", "--verify", "--deep", "--strict", staged)
        layout = Path(tmp) / "components.plist"
        run("/usr/bin/pkgbuild", "--analyze", "--root", root, layout)
        components = plistlib.loads(layout.read_bytes())
        require(len(components) == 1 and components[0]["RootRelativeBundlePath"] == app.name,
                "Expected one application")
        components[0].update(BundleIsRelocatable=False, BundleHasStrictIdentifier=True,
                             BundleIsVersionChecked=True, BundleOverwriteAction="upgrade")
        layout.write_bytes(plistlib.dumps(components))
        signing = ["--sign", signing_identity, "--timestamp"] if signing_identity else []
        run("/usr/bin/pkgbuild", "--root", root, "--identifier", identifier, "--version", version,
            "--install-location", "/Applications", "--ownership", "recommended",
            "--component-plist", layout, *signing, pkg)

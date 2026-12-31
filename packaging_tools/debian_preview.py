"""Debian server package from a clean, separately pinned product checkout. Stages files only."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

TOOLS = Path(__file__).resolve().parents[1]
PRODUCT = Path.cwd().resolve()
PIN = "f577f1735b9f5d0d1a0bd7c5faa91d6f18e49a1a"
TREE = "17c921895ce924919967337ae36c39243f84a787"
VERSION = "1.0.12+git20261231.f577f173"
WHEEL = "tollgate-1.0.12-py3-none-any.whl"
LOCK = TOOLS / "packaging_tools/debian-pins.json"
CONTROL = f"""Package: tollgate-family-server
Version: {VERSION}
Architecture: amd64
Maintainer: landjunge <landjunge@users.noreply.github.com>
Depends: python3.13, python3.13-venv
Section: misc
Priority: optional
Homepage: https://github.com/landjunge/TollGate
Description: TollGate server, offline wheel set
 Offline wheels and staging tools for separate program versions.
 Installs files only. No service is configured or started.
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args, cwd=PRODUCT):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def product_files():
    """Package files tracked by git, relative to src/, with their blob ids."""
    result = {}
    for line in git("ls-tree", "-r", PIN, "src/tollgate").splitlines():
        meta, name = line.split("\t", 1)
        result[name.removeprefix("src/")] = meta.split()[2]
    return result


def check_wheel(path):
    """The product wheel may hold only unchanged tracked files and its own metadata."""
    tracked = product_files()
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if not n.endswith("/")]
        record = next(n for n in names if n.endswith(".dist-info/RECORD"))
        rows = list(csv.reader(io.StringIO(archive.read(record).decode())))
        require({r[0] for r in rows} == set(names) and len(names) == len(set(names)), "Wheel RECORD mismatch")
        code = [n for n in names if ".dist-info/" not in n]
        for name in code:
            data = archive.read(name)
            blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
            require(tracked.get(name) == blob, "Wheel differs from source: " + name)
    missing = {n for n in tracked if n.endswith(".py")} - set(code)
    require(not missing, "Modules missing from wheel: " + ", ".join(sorted(missing)))
    return len(code)


def main():
    require(sys.platform == "linux" and os.uname().machine == "x86_64"
            and sys.version_info[:2] == (3, 13) and os.geteuid() != 0, "Linux amd64, Python 3.13, never root")
    require(git("rev-parse", "HEAD") == PIN == os.environ["PRODUCT_SHA"]
            and git("rev-parse", "HEAD^{tree}") == TREE and not git("status", "--porcelain")
            and git("rev-parse", "HEAD", cwd=TOOLS) == os.environ["REVIEWED_SHA"]
            and not git("status", "--porcelain", cwd=TOOLS), "Source identity mismatch")
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    root, out = temp / "deb", temp / "artifacts"
    payload = root / "opt/tollgate-family" / PIN
    wheels = payload / "wheels"
    out.mkdir()
    wheels.mkdir(parents=True)
    pins = {}
    for name, item in json.loads(LOCK.read_bytes()).items():
        require(re.fullmatch(r"[a-zA-Z0-9._+-]+\.whl", name)
                and item["url"] == "https://files.pythonhosted.org/packages/"
                + item["url"].split("/packages/")[1] and item["url"].endswith("/" + name), "Unexpected wheel location")
        subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
                        "--max-time", "180", "-o", wheels / name, item["url"]], check=True)
        require(sha(wheels / name) == item["sha256"], "Dependency hash mismatch: " + name)
        pins[name] = item["sha256"]
    # Build from an export so that no build output reaches the checkout.
    source = temp / "source"
    source.mkdir()
    archive = subprocess.check_output(["git", "archive", PIN], cwd=PRODUCT)
    subprocess.run(["tar", "-x", "-C", source], input=archive, check=True)
    subprocess.run([sys.executable, "-m", "pip", "--isolated", "wheel", "--no-deps", "--no-build-isolation",
                    "--no-cache-dir", "--wheel-dir", wheels, source], check=True,
                   env=dict(os.environ, SOURCE_DATE_EPOCH=git("log", "-1", "--format=%ct", PIN)))
    files = check_wheel(wheels / WHEEL)
    pins[WHEEL] = sha(wheels / WHEEL)
    require({p.name for p in wheels.iterdir()} == set(pins) and len(pins) == 21, "Unexpected wheel set")
    (payload / "pins.json").write_text(json.dumps(pins, sort_keys=True))
    (payload / "source.commit").write_text(PIN + "\n")
    shutil.copyfile(PRODUCT / "packaging_tools/release.py", payload / "release.py")
    shutil.copyfile(PRODUCT / "LICENSE", payload / "LICENSE")
    listed = sorted(p for p in payload.rglob("*") if p.is_file())
    (payload / "SHA256SUMS").write_text(
        "".join(f"{sha(p)}  {p.relative_to(payload).as_posix()}\n" for p in listed))
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN/control").write_text(CONTROL)
    for p in (root, *root.rglob("*")):
        p.chmod(0o755 if p.is_dir() else 0o644)
    package = out / "TollGate-1.0.12-f577f173-debian-server-amd64.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", root, package], check=True)
    result = {"version": VERSION, "source": PIN, "source_tree": TREE, "packaging_sha": os.environ["REVIEWED_SHA"],
              "workflow_run": os.environ["GITHUB_RUN_ID"], "target": "Debian 13 server amd64",
              "package": package.name, "sha256": sha(package), "size": package.stat().st_size,
              "product_files_verified": files, "wheels": pins, "signed": False,
              "service_started": False, "installed": False}
    (out / "debian-manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    (out / "debian-SHA256SUMS").write_text(f"{result['sha256']}  {package.name}\n")
    print("Built", package.name, result["sha256"], files, "product files")


if __name__ == "__main__":
    main()

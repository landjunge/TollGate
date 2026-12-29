"""Only temporary profiles, fake distributions and inert app directories."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest

from tollgate import paths
from tollgate.providerdb import store

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "release", ROOT / "packaging_tools/release.py"
)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("GNOM_WS", "TOLLGATE_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("TOLLGATE_PORTABLE", "0")
    return tmp_path


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_profile(home, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    old = home / ".tollgate"
    parent = "Library/Application Support" if platform == "darwin" else ".local/share"
    new = home / parent / "KiraBridge Family/TollGate"
    assert paths.data_home() == new.resolve()
    (old / "User").mkdir(parents=True)
    (new / "User").mkdir(parents=True)
    (new / "desktop.lock").touch()
    assert paths.data_home() == old.resolve()
    (new / "User/accounting.db").touch()
    assert paths.data_home() == new.resolve()
    (old / "User/keys_usage.json").touch()
    with pytest.raises(ValueError, match="Two"):
        paths.data_home()
    monkeypatch.setenv("GNOM_WS", str(old))
    assert paths.data_home() == old.resolve()
    monkeypatch.setenv("TOLLGATE_HOME", str(new))
    assert paths.data_home() == new.resolve()


def test_broken_and_shared_alias(home):
    old = home / ".tollgate"
    new = paths.internal_dir(home)
    old.symlink_to(new)
    with pytest.raises(ValueError):
        paths.data_home()
    (new / "User").mkdir(parents=True)
    (new / "User/provider.db").touch()
    assert paths.data_home() == new.resolve()


def test_desk_starters(home):
    for name in "run desk-ready desk-up desk-check live_smoke demo-agent-safety ten-minute e2e-gnom-hub".split():
        script = ROOT / f"scripts/{name}.sh"
        assert "/profile.sh" in script.read_text()
        subprocess.run(["bash", "-n", script], check=True)
    (home / "WS-gnom-hub-v1/User").mkdir(parents=True)
    (home / ".tollgate/User").mkdir(parents=True)
    (home / ".tollgate/User/accounting.db").touch()
    command = [
        "bash",
        "-ec",
        'source "$1"; echo "$TOLLGATE_HOME"; umask',
        "_",
        ROOT / "scripts/profile.sh",
    ]
    env = dict(
        os.environ,
        PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    )
    lines = subprocess.check_output(command, text=True, env=env).splitlines()
    assert lines == [str(paths.data_home()), "0077"]
    user = paths.internal_dir(home) / "User"
    user.mkdir(parents=True)
    (user / "provider.db").touch()
    result = subprocess.run(command, env=env, capture_output=True)
    assert result.returncode and not result.stdout


def test_server_path(home, monkeypatch):
    data = home / "server/data"
    with pytest.raises(store.ProviderDBError):
        store.server_directory(data)
    assert not data.exists()
    assert store.server_directory(data, bootstrap=True) == data.resolve()
    data.mkdir(parents=True)
    with pytest.raises(store.ProviderDBError):
        store.server_directory(home / "User", bootstrap=True)
    db = data / "provider.db"
    store.connect(db, server=True).close()
    with pytest.raises(store.ProviderDBError):
        store.server_directory(data, bootstrap=True)
    with pytest.raises(store.ProviderDBError, match="role"):
        store.connect(db)
    monkeypatch.setenv("TOLLGATE_HOME", str(data))
    with pytest.raises(ValueError):
        paths.data_home()
    replica = home / "replica.db"
    store.connect(replica).close()
    with pytest.raises(store.ProviderDBError, match="role"):
        store.connect(replica, server=True)


def wheel(folder, version, missing=False):
    dist = f"tollgate-{version}"
    wheel = folder / f"{dist}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        prefix = dist + ".dist-info/"
        z.writestr(
            prefix + "WHEEL",
            "Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        meta = f"Metadata-Version: 2.1\nName: tollgate\nVersion: {version}\n"
        z.writestr(
            prefix + "METADATA",
            meta + ("Requires-Dist: absent-fixture\n" if missing else ""),
        )
        for name in (
            "__init__",
            "providerdb/__init__",
            "providerdb/server",
            "providerdb/backup",
            "hausmeister",
            "mcp",
        ):
            z.writestr("tollgate/" + name + ".py", "# inert fixture\n")
        z.writestr(
            prefix + "RECORD",
            "".join(n + ",,\n" for n in z.namelist() + [prefix + "RECORD"]),
        )
    return {wheel.name: release.digest(wheel)}


def test_debian_offline_install(home):
    py = shutil.which("python3.13")
    if not py:
        pytest.skip("Offline installer requires Python 3.13")
    base = home / "tollgate-server"
    base.mkdir()
    data = base / "data"
    data.mkdir()
    (data / "provider.db").write_bytes(b"synthetic")
    before = release.tree_id(data)

    def stage(pins):
        return release.stage_debian(base, home, pins, Path(py))

    pins = wheel(home, "1.0")
    with pytest.raises(ValueError):
        stage(dict.fromkeys(pins, "0" * 64))
    first = stage(pins)
    sha = release.tree_id(first)
    release.switch_debian(base, first, None, sha)
    assert stage(pins) == first
    release.switch_debian(base, first, first, sha)
    with pytest.raises(subprocess.CalledProcessError):
        stage(wheel(home, "1.1", missing=True))
    assert (base / "current").resolve() == first.resolve()
    second = stage(wheel(home, "2.0"))
    with pytest.raises(ValueError):
        release.switch_debian(base, second, None, release.tree_id(second))
    release.switch_debian(base, second, first, release.tree_id(second))
    assert (base / "current").resolve() == second.resolve()
    release.switch_debian(base, first, second, sha)
    assert (base / "current").resolve() == first.resolve()
    (first / "venv/changed").touch()
    with pytest.raises(ValueError):
        stage(pins)
    assert release.tree_id(data) == before


def test_mac_exchange(home, monkeypatch):
    live = home / "TollGate.app"
    slot = home / ".TollGate-stage"
    monkeypatch.setattr(release, "_run", lambda *args: None)

    def bundle(version):
        res = slot / "Contents/Resources"
        runtime = res / "runtime/bin/python3.14"
        runtime.parent.mkdir(parents=True)
        runtime.write_text(version)
        runtime.chmod(0o700)
        (res / "backend").mkdir()
        (res / "backend/backend_host.py").touch()
        return release.tree_id(slot)

    one = bundle("1")
    release.switch_mac(home, slot, one, None)
    release.switch_mac(home, slot, one, one)
    two = bundle("2")
    with pytest.raises(ValueError):
        release.switch_mac(home, slot, "bad", one)
    assert release.tree_id(live) == one
    release.switch_mac(home, slot, two, one)
    assert release.tree_id(live) == two and release.tree_id(slot) == one
    release.switch_mac(home, slot, one, two)
    assert release.tree_id(live) == one
    (slot / "Contents/Resources/runtime-python.txt").touch()
    with pytest.raises(ValueError):
        release.switch_mac(home, slot, release.tree_id(slot), one)


def test_one_agent(home):
    old = {
        "Label": "local.tollgate.catalog-sync",
        "StartInterval": 28800,
        "ProgramArguments": ["external", "-IB", "-c", "# sync_once"],
    }
    new = release.mac_agent(old, home / "TollGate.app")
    assert new["StartInterval"] == old["StartInterval"]
    assert new["ProgramArguments"][0].endswith("runtime/bin/python3.14")
    assert "backend/src" in new["ProgramArguments"][-1]
    assert release.mac_agent(new, home / "TollGate.app") == new


def test_explicit_legacy_rollback(home, monkeypatch):
    monkeypatch.setattr(release, "_run", lambda *args: None)
    live = home / "TollGate.app"
    live.mkdir()
    slot = home / ".TollGate-old"
    res = slot / "Contents/Resources"
    (res / "backend").mkdir(parents=True)
    (res / "backend/backend_host.py").touch()
    (res / "runtime-python.txt").write_text("~/tollgate/.venv/bin/python")
    venv = home / "tollgate/.venv"
    exe = venv / "bin/python"
    exe.parent.mkdir(parents=True)
    exe.write_text("fixture")
    exe.chmod(0o700)
    pair = release.tree_id(venv), release.digest(exe)
    old, new = release.tree_id(slot), release.tree_id(live)
    with pytest.raises(ValueError):
        release.switch_mac(home, slot, old, new, legacy_rollback=("invalid", pair[1]))
    release.switch_mac(home, slot, old, new, legacy_rollback=pair)
    assert release.tree_id(live) == old and release.tree_id(slot) == new


def test_server_rejects_foreign_database(home):
    import sqlite3

    store.connect(home / "provider.db", server=True).close()
    db = sqlite3.connect(home / "auth.db")
    db.execute("CREATE TABLE unrelated (id INTEGER)")
    db.close()
    with pytest.raises(store.ProviderDBError, match="authentication"):
        store.server_directory(home)

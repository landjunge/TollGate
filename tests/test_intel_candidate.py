"""Offline contracts for the Intel workflow. No app build, signing or launch."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native/macos"
WORKFLOW = (ROOT / ".github/workflows/intel-candidate.yml").read_text()


def load(name):
    spec = importlib.util.spec_from_file_location(name, NATIVE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("build_candidate")
verifier = load("verify_intel")


def test_manual_dispatch_only_once_and_checked_archive():
    assert (
        WORKFLOW.split("on:\n", 1)[1].split("permissions:", 1)[0].splitlines()[0]
        == "  workflow_dispatch:"
    )
    assert "runs-on: macos-15-intel" in WORKFLOW
    assert "permissions:\n  contents: read" in WORKFLOW
    assert "persist-credentials: false" in WORKFLOW
    assert WORKFLOW.count("native/macos/build_candidate.py") == 1
    assert WORKFLOW.count("actions/upload-artifact@") == 1
    assert "TOLLGATE_PYTHON: '" + builder.HOME_RUNTIME + "'" in WORKFLOW
    markers = [
        "git rev-parse HEAD",
        "intel_icon.sh",
        "build_candidate.py",
        "ditto -c",
        "ditto -x",
        "codesign --verify --deep --strict",
        "lipo -archs",
        'python3 -IB "$verifier"',
        "shasum -a 256 -c",
        "actions/upload-artifact@",
    ]
    assert [WORKFLOW.index(m) for m in markers] == sorted(
        WORKFLOW.index(m) for m in markers
    )


@pytest.mark.parametrize(
    "sha,attempt,ok",
    [
        ("a" * 40, "1", True),
        ("b" * 40, "1", False),
        ("a" * 7, "1", False),
        ("a" * 40, "2", False),
        ("$(exit 0)", "1", False),
    ],
)
def test_dispatch_gate(sha, attempt, ok):
    guard = WORKFLOW.split("run: |", 1)[1].split('[[ "$(uname', 1)[0]
    result = subprocess.run(
        ["bash", "-c", guard],
        check=False,
        env={
            "REVIEWED_SHA": sha,
            "GITHUB_SHA": "a" * 40,
            "GITHUB_RUN_ATTEMPT": attempt,
        },
    )
    assert (result.returncode == 0) is ok


def test_runtime_contract_has_no_runner_fallback(monkeypatch, tmp_path):
    run = Mock(return_value=type("Reply", (), {"stdout": '{"python":"3.11"}'})())
    monkeypatch.setattr(builder, "run", run)
    assert (
        builder.runtime_contract("~/tollgate/.venv/bin/python", NATIVE)["check"]
        == "required_at_launch"
    )
    for value in (
        "",
        "python3",
        "~/other/bin/python",
        "$HOME/tollgate/.venv/bin/python",
        str(tmp_path),
        str(tmp_path / "absent"),
    ):
        with pytest.raises(ValueError):
            builder.runtime_contract(value, NATIVE)
    run.assert_not_called()
    assert builder.runtime_contract(sys.executable, NATIVE)["python"] == "3.11"
    run.assert_called_once_with(
        sys.executable, "-I", "-B", str(NATIVE / "backend_host.py"), "--check"
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="Swift Foundation check on macOS")
def test_only_swift_runtime_initializer(tmp_path):
    # Interpret only the resolver with fixture files. No product or Python launcher runs.
    source = (NATIVE / "NativeBackend.swift").read_text()
    fragment = source[
        source.index("struct NativeBackendRuntime") : source.index("    func check()")
    ]
    assert '["-I", "-B", bootstrap, "--check"]' in source
    home = tmp_path / "User Home"
    venv = home / "tollgate/.venv/bin/python"
    venv.parent.mkdir(parents=True)
    explicit = tmp_path / "other-python"
    explicit.touch(mode=0o700)
    venv.symlink_to(explicit)
    script = (
        "import Foundation\n"
        + fragment
        + """
    }
    let dir = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    let home = dir.appendingPathComponent("User Home")
    func selected(_ value: String) throws -> String? {
        try value.write(to: dir.appendingPathComponent("runtime-python.txt"), atomically: true, encoding: .utf8)
        return NativeBackendRuntime(resources: dir, home: home)?.executable.path
    }
    for value in ["~/tollgate/.venv/bin/python",dir.path+"/other-python",dir.path,"python","~/other"] {
        print(try selected(value) ?? "missing")
    }
    try FileManager.default.removeItem(at: home.appendingPathComponent("tollgate/.venv/bin/python"))
    print(try selected("~/tollgate/.venv/bin/python") ?? "missing")
    """
    )
    result = subprocess.run(
        ["swift", "-"],
        cwd=tmp_path,
        check=False,
        input=script,
        text=True,
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(venv), str(explicit)] + ["missing"] * 4


def test_portable_copy_keeps_manifest_and_rejects_leaks(tmp_path, monkeypatch):
    folder = tmp_path / "np"
    shutil.copytree(ROOT / "src/tollgate/static/np", folder)
    builder.portable_appbar(folder)
    builder.check_portable_paths(folder)
    assert (
        "originalLocalRepository"
        not in (folder / "networkpunkt-appbar-assets.json").read_text()
    )
    for line in (folder / "networkpunkt-appbar-SHA256SUMS").read_text().splitlines():
        sha, name = line.split("  ")
        assert builder.sha(folder / name) == sha
    monkeypatch.setenv("RUNNER_TEMP", "/synthetic/runner")
    for marker in (
        b"/Users/person/x",
        b"/home/example",
        "/synthetic/runner/temp".encode("utf-16le"),
    ):
        (folder / "fixture").write_bytes(marker)
        with pytest.raises(ValueError, match="Local path"):
            builder.check_portable_paths(folder)


def test_pinned_icon_sources():
    for line in (NATIVE / "intel-icons.sha256").read_text().splitlines():
        sha, name = line.split("  ")
        assert builder.sha(ROOT / name) == sha
    assert verifier.ICON_SHA256 in (NATIVE / "intel_icon.sh").read_text()


def test_archive_verification(tmp_path, monkeypatch):
    resources = tmp_path / "Contents/Resources"
    resources.mkdir(parents=True)
    binary = tmp_path / "Contents/MacOS/TollGateHost"
    binary.parent.mkdir()
    binary.write_bytes(b"fixture")
    icon = resources / "TollGate.icns"
    icon.write_bytes(b"fixture icon")
    monkeypatch.setattr(verifier, "ICON_SHA256", builder.sha(icon))
    (resources / "runtime-python.txt").write_text(builder.HOME_RUNTIME + "\n")
    evidence = {
        "source_pin": "a" * 40,
        "source_dirty": False,
        "architecture": "x86_64",
        "codesign_verified": True,
        "runtime_bundled": False,
        "runtime_python": builder.HOME_RUNTIME,
        "icns_sha256": builder.sha(icon),
        "binary_sha256": builder.sha(binary),
        "app": "/Users/runner/build",
        "files": [
            {"path": str(p.relative_to(tmp_path)), "sha256": builder.sha(p)}
            for p in sorted(tmp_path.rglob("*"))
            if p.is_file()
        ],
    }
    proof = verifier.verify(tmp_path, evidence, "a" * 40)
    assert "/Users/" not in json.dumps(proof)
    for field, value in (
        ("architecture", "arm64"),
        ("source_pin", "b" * 40),
        ("codesign_verified", False),
        ("icns_sha256", "c" * 64),
        ("binary_sha256", "d" * 64),
    ):
        with pytest.raises(ValueError):
            verifier.verify(tmp_path, dict(evidence, **{field: value}), "a" * 40)
    binary.write_bytes(b"modified")
    with pytest.raises(ValueError, match="Archive differs"):
        verifier.verify(tmp_path, evidence, "a" * 40)

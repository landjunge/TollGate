"""Offline contracts for local Intel and GitHub ARM. No app build, signing or launch."""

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
WORKFLOW = (ROOT / ".github/workflows/arm64-pkg.yml").read_text()


def load(name):
    spec = importlib.util.spec_from_file_location(name, NATIVE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("build_candidate")
verifier = load("verify_intel")


def test_github_packages_only_arm_on_explicit_request():
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        for bad in ("macos-15-intel", "build/intel-", "build/arm64-", ".dmg", "hdiutil"):
            assert bad not in path.read_text()
    assert "workflow_dispatch:" in WORKFLOW and "push:" not in WORKFLOW
    assert "architecture: arm64" in WORKFLOW and '[[ "$(uname -m)" == arm64' in WORKFLOW
    assert "default: macos-26" in WORKFLOW and "options: [macos-26, macos-15, xcode-27]" in WORKFLOW
    assert ("(inputs.arm_image == 'macos-26' || inputs.arm_image == 'macos-15' || "
            "inputs.arm_image == 'xcode-27')") in WORKFLOW
    runners = [line.strip() for line in WORKFLOW.splitlines() if line.strip().startswith("runs-on:")]
    assert runners == [
        "runs-on: ${{ inputs.arm_image == 'macos-15' && 'macos-15' || "
        "inputs.arm_image == 'xcode-27' && 'xcode-27' || 'macos-26' }}"
    ]
    assert "permissions:\n  contents: read" in WORKFLOW
    assert WORKFLOW.count("persist-credentials: false") == 2
    assert "ref: ${{ github.sha }}" in WORKFLOW and "ref: ${{ env.PRODUCT_SHA }}" in WORKFLOW
    assert WORKFLOW.count("actions/upload-artifact@") == 1
    assert "*-macos-arm64.pkg" in WORKFLOW
    markers = ["GITHUB_REF", "actions/checkout@", "git rev-parse HEAD", "intel_icon.sh",
               "mac_preview.py", "shasum -a 256 -c", "actions/upload-artifact@"]
    assert [WORKFLOW.index(m) for m in markers] == sorted(WORKFLOW.index(m) for m in markers)


SHA = "abcdef0123456789" * 2 + "01234567"


@pytest.mark.parametrize("override", [
    {}, {"GITHUB_EVENT_NAME": "push"}, {"GITHUB_RUN_ATTEMPT": "2"},
    {"REVIEWED_SHA": "b" * 40}, {"GITHUB_REF": "refs/heads/build/arm64-" + SHA},
    {"GITHUB_REF": "refs/heads/build/intel-" + SHA}, {"GITHUB_REF": "refs/tags/main"},
    *[dict(GITHUB_SHA=val, REVIEWED_SHA=val) for val in (SHA.upper(), SHA[:39], "z" * 40)],
])
def test_dispatch_gate(override):
    guard = WORKFLOW.split("run: |", 1)[1].split('[[ "$(uname', 1)[0]
    result = subprocess.run(["bash", "-c", guard], check=False, env={
        "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": SHA, "REVIEWED_SHA": SHA, **override,
    })
    assert (result.returncode == 0) == (not override)


def test_runtime_contract_has_no_runner_fallback(monkeypatch, tmp_path):
    run = Mock(return_value=type("Reply", (), {"stdout": '{"python":"3.11"}'})())
    monkeypatch.setattr(builder, "run", run)

    def contract(selected):
        runtime = builder.stage_runtime(tmp_path, None, selected)
        return builder.runtime_contract(runtime, NATIVE)

    assert contract(builder.HOME_RUNTIME)["check"] == "required_at_launch"
    for value in (
        "",
        "python3",
        "~/other/bin/python",
        "$HOME/tollgate/.venv/bin/python",
        str(tmp_path),
        str(tmp_path / "absent"),
    ):
        with pytest.raises(ValueError):
            contract(value)
    run.assert_not_called()
    assert contract(sys.executable)["python"] == "3.11"
    run.assert_called_once_with(
        sys.executable, "-I", "-B", str(NATIVE / "backend_host.py"), "--check"
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="Swift Foundation check on macOS")
def test_only_swift_runtime_initializer(tmp_path):
    # Interpret only the resolver with fixture files. No product or Python launcher runs.
    source = (NATIVE / "NativeBackend.swift").read_text()
    fragment = source[
        source.index("struct NativeBackendRuntime") : source.index("    func prerequisites(")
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
        ("runtime_bundled", True),
        ("runtime_python", "/legacy/bin/python"),
        ("runtime_python", "Contents/Resources/runtime/bin/python3.14"),
        ("architecture", "arm64"),
        ("source_pin", "b" * 40),
        ("codesign_verified", False),
        ("icns_sha256", "c" * 64),
        ("binary_sha256", "d" * 64),
    ):
        with pytest.raises(ValueError):
            verifier.verify(tmp_path, dict(evidence, **{field: value}), "a" * 40)
    bundled = resources / "runtime"
    bundled.mkdir()
    with pytest.raises(ValueError, match="bundled runtime"):
        verifier.verify(tmp_path, evidence, "a" * 40)
    bundled.rmdir()
    binary.write_bytes(b"modified")
    with pytest.raises(ValueError, match="Archive differs"):
        verifier.verify(tmp_path, evidence, "a" * 40)

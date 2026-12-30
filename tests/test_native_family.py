"""Exercise the shipped native receipt, IPC and loopback bootstrap."""

import importlib.util
import json
import os
import secrets
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native/macos"


@pytest.fixture(scope="module")
def native_fixture(tmp_path_factory):
    if not shutil.which("swiftc"):
        if sys.platform == "darwin":
            pytest.fail("macOS acceptance requires swiftc")
        pytest.skip("Swift fixture needs swiftc; Cocoa host is macOS-only")
    binary = tmp_path_factory.mktemp("native-fixture") / "fixture"
    sources = [
        NATIVE / "FamilySwitch.swift",
        ROOT / "tests/fixtures/native_family/Fixture.swift",
    ]
    if sys.platform == "darwin":
        sources.append(NATIVE / "NativeBackend.swift")
    result = subprocess.run(
        ["swiftc", *map(str, sources), "-o", str(binary)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return binary


def invoke(binary, *arguments, data=b""):
    return (
        subprocess.run(
            [str(binary), *map(str, arguments)],
            input=data,
            capture_output=True,
            check=True,
            timeout=15,
        )
        .stdout.decode()
        .strip()
    )


GOOD = {
    "success": True,
    "active_product": "threaddesk",
    "visible_family_windows": 1,
    "actual_outer_bounds": {"x": -10, "y": 0, "width": 1360, "height": 780},
}


@pytest.mark.parametrize(
    "change,status,expected",
    [
        ({}, 0, "focused"),
        ({}, 2, "uncertain"),
        ({"success": 1}, 0, "uncertain"),
        ({"success": "true"}, 0, "uncertain"),
        ({"active_product": "tollgate"}, 0, "uncertain"),
        ({"execution_outcome_unknown": True}, 0, "uncertain"),
        ({"execution_outcome_unknown": 0}, 0, "uncertain"),
        ({"error": {"code": "busy"}}, 0, "uncertain"),
        ({"visible_family_windows": True}, 0, "uncertain"),
        ({"visible_family_windows": 2}, 0, "uncertain"),
        ({"visible_family_windows": 1.0}, 0, "uncertain"),
        ({"actual_outer_bounds": {}}, 0, "uncertain"),
        (
            {"actual_outer_bounds": {"x": True, "y": 0, "width": 1, "height": 1}},
            0,
            "uncertain",
        ),
        (
            {"actual_outer_bounds": {"x": 0, "y": 0, "width": 0, "height": 1}},
            0,
            "uncertain",
        ),
        (
            {
                "success": False,
                "execution_outcome_unknown": False,
                "error": {"code": "denied"},
            },
            2,
            "failed",
        ),
        ({"success": False, "execution_outcome_unknown": False}, 2, "uncertain"),
        (
            {
                "success": False,
                "execution_outcome_unknown": False,
                "error": {"code": "denied"},
            },
            0,
            "uncertain",
        ),
        (
            {
                "success": False,
                "execution_outcome_unknown": True,
                "error": {"code": "denied"},
            },
            3,
            "uncertain",
        ),
    ],
)
def test_real_swift_receipt(native_fixture, change, status, expected):
    assert (
        invoke(
            native_fixture,
            "receipt",
            "threaddesk",
            status,
            data=json.dumps({**GOOD, **change}).encode(),
        )
        == expected
    )


@pytest.mark.parametrize("data", [b"[]", b"not json", b"{}", b"{" + b"x" * 65536])
def test_malformed_receipts_remain_unknown(native_fixture, data):
    assert invoke(native_fixture, "receipt", "threaddesk", 0, data=data) == "uncertain"


def test_native_ipc_drains_both_pipes_and_preserves_result(native_fixture):
    code = "import os; os.write(2,b'e'*50000); os.write(1,b'x'*50000)"
    value = json.loads(invoke(native_fixture, "ipc", 3, sys.executable, "-c", code))
    assert value == {"confirmed": True, "status": 0, "text": "x" * 50000}


def test_native_ipc_bounds_output_and_timeout_without_replay(native_fixture):
    for code, timeout in [
        ("import os; os.write(1,b'x'*100000)", 2),
        ("import os,time; print(os.getpid(),flush=True); time.sleep(10)", 1),
        (
            "import os,time,signal; signal.signal(signal.SIGTERM,signal.SIG_IGN); print(os.getpid(),flush=True); time.sleep(10)",
            1,
        ),
    ]:
        value = json.loads(
            invoke(native_fixture, "ipc", timeout, sys.executable, "-c", code)
        )
        assert value["confirmed"] is False
        if value["text"].strip().isdigit():
            with pytest.raises(ProcessLookupError):
                os.kill(int(value["text"].strip()), 0)


def test_native_ipc_does_not_wait_for_descendant_pipe_eof(
    native_fixture, tmp_path, capsys
):
    # Keep the existing 1s IPC deadline and 2s pipe holder. The child publishes
    # readiness before the leader writes a real receipt and exits. Thus UNKNOWN
    # cannot be justified by failing to start the interpreter or losing output.
    ready = tmp_path / "holder.json"
    code = """import os,time,json,pathlib,sys
leader=os.getpid()
pid=os.fork()
if pid==0:
    marker=pathlib.Path(sys.argv[1]); pending=marker.with_suffix('.pending')
    pending.write_text(json.dumps({'leader':leader,'holder':os.getpid()})); pending.replace(marker)
    time.sleep(2); os._exit(0)
while not pathlib.Path(sys.argv[1]).exists(): time.sleep(.001)
print(sys.argv[2],flush=True)
os._exit(0)
"""
    start = time.monotonic()
    value = json.loads(
        invoke(
            native_fixture,
            "ipc-diagnostic",
            1,
            sys.executable,
            "-c",
            code,
            ready,
            json.dumps(GOOD),
        )
    )
    diagnostic = {
        "platform": sys.platform,
        "receipt": value,
        "wall_ms": (time.monotonic() - start) * 1000,
    }
    assert ready.is_file(), diagnostic
    # Observe only this fresh fixture leader, never argv, stores or other agents.
    if sys.platform == "linux":
        leader = json.loads(ready.read_text())["leader"]
        try:
            state = next(
                line
                for line in Path(f"/proc/{leader}/status").read_text().splitlines()
                if line.startswith("State:")
            )
        except FileNotFoundError:
            state = "absent"
        diagnostic["leader_kernel_state"] = state
        assert state == "absent" or state.split()[1] in {"Z", "X"}, diagnostic
    # Emit the full synthetic receipt even when pytest captures passing tests.
    with capsys.disabled():
        print(
            "Native EOF diagnostic: " + json.dumps(diagnostic, sort_keys=True),
            flush=True,
        )
    assert json.loads(value["text"]) == GOOD, diagnostic
    # Native completion must occur while the holder still retains its pipe.
    assert value["elapsed_ms"] < 2000, diagnostic
    if sys.platform == "linux" and value["confirmed"] is False:
        # corelibs Foundation may keep isRunning true until descendant EOF.
        # A deadline without confirmed exit is UNKNOWN, never a focused result.
        assert 1000 <= value["elapsed_ms"] < 2000, diagnostic
        assert value["status"] in {-999, 0}, diagnostic
    else:
        # macOS MUST still confirm the positive EOF case. No skip or relaxation.
        assert value["confirmed"] is True and value["status"] == 0, diagnostic


def test_main_actor_remains_responsive_and_unknown_stays_blocked(native_fixture):
    assert (
        invoke(native_fixture, "responsive", sys.executable)
        == "responsive late_receipt next_user_switch unknown_no_replay"
    )


def test_native_origin_callback_and_fixed_arguments(native_fixture):
    assert invoke(native_fixture, "origin") == "origin frame port callback argv"


@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin listener handoff")
def test_actual_foundation_listener_handoff(native_fixture):
    assert (
        invoke(native_fixture, "listener", sys.executable) == "inherited_owned_listener"
    )


def test_runtime_preflight_does_not_start_product_or_write_state(tmp_path):
    state = tmp_path / "unused-state"
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(NATIVE / "backend_host.py"), "--check"],
        env={**os.environ, "TOLLGATE_HOME": str(state)},
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert set(json.loads(result.stdout)["dependencies"]) == {
        "fastapi",
        "uvicorn",
        "pydantic",
    }
    assert not state.exists()


@pytest.fixture
def candidate_builder():
    spec = importlib.util.spec_from_file_location(
        "build_candidate", NATIVE / "build_candidate.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    return builder


def test_builder_preserves_existing_candidate_and_refuses_production_paths(
    candidate_builder, tmp_path
):
    builder = candidate_builder
    old = tmp_path / "TollGate.app"
    old.mkdir()
    marker = old / "keep"
    marker.write_text("original candidate")
    with pytest.raises(ValueError, match="Refusing to replace"):
        builder.output_paths(old, tmp_path / "proof.json")
    assert marker.read_text() == "original candidate"
    with pytest.raises(ValueError, match="Production Applications"):
        builder.output_paths(
            Path("/Applications/TollGate.app"), tmp_path / "proof.json"
        )


@pytest.mark.parametrize("mode", ["bundled", "absolute", "home"])
def test_candidate_builder_runtime_layout(candidate_builder, monkeypatch, tmp_path, mode):
    builder = candidate_builder
    bundled = mode == "bundled"
    root = tmp_path / "source"
    native = root / "native/macos"
    native.mkdir(parents=True)
    for name in ("Info.plist", "backend_host.py", "KirOS.png", "Help.json"):
        shutil.copy2(NATIVE / name, native / name)
    (root / "src/tollgate").mkdir(parents=True)
    shutil.copytree(ROOT / "src/tollgate/static/np", root / "src/tollgate/static/np")
    (root / "LICENSE").write_text("fixture license")
    icon = tmp_path / "TollGate.icns"
    icon.write_bytes(b"icns fixture")
    external = tmp_path / "external-python"
    external.touch(mode=0o700)
    supplied = tmp_path / "prepared-runtime"
    (supplied / "bin").mkdir(parents=True)
    (supplied / "bin/interpreter").touch(mode=0o700)
    (supplied / "bin/python3.14").symlink_to("interpreter")
    out = tmp_path / "Moved TollGate.app"
    evidence = tmp_path / "evidence.json"
    monkeypatch.setattr(builder, "ROOT", root)
    monkeypatch.setattr(builder, "sys", SimpleNamespace(platform="darwin", version_info=(3, 11)))
    monkeypatch.setattr(builder, "clean_source", lambda checkout: "a" * 40)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(builder.os, "uname", lambda: SimpleNamespace(machine="x86_64"))
    monkeypatch.setenv("TOLLGATE_APP_OUT", str(out))
    monkeypatch.setenv("TOLLGATE_EVIDENCE_OUT", str(evidence))
    monkeypatch.setenv("TOLLGATE_ICNS", str(icon))
    monkeypatch.setenv(
        "TOLLGATE_PYTHON", "~/tollgate/.venv/bin/python" if mode == "home" else str(external)
    )
    if bundled:
        monkeypatch.setenv("TOLLGATE_BUNDLED_RUNTIME", str(supplied))
    else:
        monkeypatch.delenv("TOLLGATE_BUNDLED_RUNTIME", raising=False)
    checked = []
    arch_checks = []

    def fake_run(*args, cwd=None):
        stdout = ""
        if args[-1] == "--check":
            checked.append(Path(args[0]))
            assert args[1:] == ("-I", "-B", str(native / "backend_host.py"), "--check")
            stdout = '{"python":"3.14.4","dependencies":{}}'
        elif args[0] == "swiftc":
            assert cwd == native and "NativeBackend.swift" in args
            if "-o" in args:
                Path(args[-1]).write_bytes(b"mock Swift output")
        elif args[0] == "lipo":
            if args[1] == "-archs":
                stdout = "x86_64"
            else:
                assert args[2:] == ("-verify_arch", "x86_64")
                arch_checks.append(Path(args[1]))
        else:
            assert args[0] == "codesign"
        return SimpleNamespace(stdout=stdout, stderr="")

    monkeypatch.setattr(builder, "run", fake_run)
    builder.main(source_root=root)

    resources = out / "Contents/Resources"
    assert (resources / "Showbox/tollgate.json").is_file()
    assert len(list((resources / "ProductHeader").glob("*.png"))) == 6
    assert (resources / "KirOS.png").read_bytes() == (NATIVE / "KirOS.png").read_bytes()
    result = json.loads(evidence.read_text())
    assert result["runtime_bundled"] is bundled
    if bundled:
        assert len(checked) == 1
        runtime = resources / "runtime/bin/python3.14"
        assert runtime.readlink() == Path("interpreter")
        assert os.access(runtime, os.X_OK)
        assert not (resources / "runtime-python.txt").exists()
        assert result["runtime_python"] == str(runtime.relative_to(out))
        assert checked[0].parts[-3:] == ("runtime", "bin", "python3.14")
        assert checked[0] != supplied / "bin/python3.14"
        assert arch_checks == checked
    elif mode == "absolute":
        assert (resources / "runtime-python.txt").read_text() == f"{external}\n"
        assert not (resources / "runtime").exists()
        assert result["runtime_python"] == str(external)
        assert checked == [external] and not arch_checks
    else:
        literal = "~/tollgate/.venv/bin/python"
        assert (resources / "runtime-python.txt").read_text() == f"{literal}\n"
        assert not (resources / "runtime").exists()
        assert result["runtime_python"] == literal
        assert result["runtime_prerequisites"] == {
            "check": "required_at_launch",
            "minimum_python": "3.11",
        }
        assert not checked and not arch_checks


def test_candidate_builder_refuses_escaping_runtime_link(candidate_builder, tmp_path):
    source = tmp_path / "runtime"
    (source / "bin").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.touch(mode=0o700)
    (source / "bin/python3.14").symlink_to("../../outside")
    resources = tmp_path / "Resources"
    resources.mkdir()
    with pytest.raises(ValueError, match="Runtime symlink must stay inside"):
        candidate_builder.stage_runtime(resources, source, str(outside))
    assert not list(resources.iterdir())


INVALID_RUNTIME_SELECTORS = (
    "python3",
    "./venv/bin/python",
    "~/other/bin/python",
    "~/tollgate/.venv/bin/../bin/python",
    "~other/tollgate/.venv/bin/python",
    "$HOME/tollgate/.venv/bin/python",
    "/bin/sh\n/bin/bash",
)


def test_candidate_builder_rejects_unrecognised_runtime_selectors(candidate_builder, tmp_path):
    for selected in INVALID_RUNTIME_SELECTORS:
        with pytest.raises(ValueError, match="absolute path or"):
            candidate_builder.stage_runtime(tmp_path, None, selected)
    assert not list(tmp_path.iterdir())


def test_candidate_build_launcher_separates_build_python_from_home_selector(tmp_path):
    selector = "~/tollgate/.venv/bin/python"
    env = {"PATH": os.defpath, "TOLLGATE_PYTHON": selector}
    command = ["/bin/bash", str(NATIVE / "build.sh")]
    rejected = subprocess.run(
        command, env=env, capture_output=True, text=True, check=False, timeout=5
    )
    assert rejected.returncode == 2 and "TOLLGATE_BUILD_PYTHON" in rejected.stderr
    build_python = tmp_path / "build-python"
    build_python.write_text('#!/bin/sh\nprintf "%s\\n" "$TOLLGATE_PYTHON" "$1"\n')
    build_python.chmod(0o700)
    ran = subprocess.run(
        command, env={**env, "TOLLGATE_BUILD_PYTHON": str(build_python)},
        capture_output=True, text=True, check=True, timeout=5,
    )
    assert ran.stdout.splitlines() == [selector, str(NATIVE / "build_candidate.py")]


@pytest.mark.skipif(sys.platform != "darwin", reason="Native backend resolver is macOS-only")
def test_native_resolves_bundled_and_legacy_runtime_with_check_stub(native_fixture, tmp_path):
    resources = tmp_path.resolve() / "Moved TollGate.app/Contents/Resources"
    resources.mkdir(parents=True)
    external = tmp_path.resolve() / "external-python"
    bootstrap = shlex.quote(str(resources / "backend/backend_host.py"))
    check_stub = (
        "#!/bin/sh\n"
        f'[ "$#" -eq 4 ] && [ "$1" = -I ] && [ "$2" = -B ] && [ "$3" = {bootstrap} ] && [ "$4" = --check ]\n'
    )
    external.write_text(check_stub)
    external.chmod(0o700)
    legacy = resources / "runtime-python.txt"
    legacy.write_text("external-python\n")
    assert invoke(native_fixture, "runtime-path", resources) == "unavailable"
    legacy.write_text(f"{external}\n")
    assert invoke(native_fixture, "runtime-path", resources) == str(external)
    assert invoke(native_fixture, "runtime-check", resources) == "confirmed"

    runtime = resources / "runtime/bin/python3.14"
    runtime.parent.mkdir(parents=True)
    assert invoke(native_fixture, "runtime-path", resources) == "unavailable"
    runtime.touch(mode=0o600)
    assert invoke(native_fixture, "runtime-path", resources) == "unavailable"
    runtime.unlink()
    interpreter = runtime.with_name("interpreter")
    interpreter.write_text(check_stub)
    interpreter.chmod(0o700)
    runtime.symlink_to(interpreter.name)
    assert invoke(native_fixture, "runtime-path", resources) == str(runtime)
    assert invoke(native_fixture, "runtime-check", resources) == "confirmed"
    runtime.unlink()
    runtime.symlink_to(external)
    assert invoke(native_fixture, "runtime-path", resources) == "unavailable"
    assert invoke(native_fixture, "runtime-check", resources) == "rejected"


@pytest.mark.skipif(sys.platform != "darwin", reason="Native backend resolver is macOS-only")
def test_native_home_selector_preserves_venv_path_and_rejects_other_expansions(
    native_fixture, tmp_path
):
    root = tmp_path.resolve()
    resources = root / "Resources"
    resources.mkdir()
    marker = resources / "runtime-python.txt"
    home = root / "Target Home"
    runtime = home / "tollgate/.venv/bin/python"
    runtime.parent.mkdir(parents=True)
    external = root / "python-stub"
    external.write_text('#!/bin/sh\n[ "$4" = "--check" ]\n')
    external.chmod(0o700)
    runtime.symlink_to(external)

    marker.write_text("~/tollgate/.venv/bin/python\n")
    assert invoke(native_fixture, "runtime-path", resources, home) == str(runtime)
    assert invoke(native_fixture, "runtime-check", resources, home) == "confirmed"
    assert invoke(native_fixture, "runtime-path", resources, root / "Other Home") == "unavailable"
    bundled = resources / "runtime/bin/python3.14"
    bundled.parent.mkdir(parents=True)
    bundled.symlink_to(external)
    assert invoke(native_fixture, "runtime-path", resources, home) == "unavailable"
    bundled.unlink()
    bundled.parent.rmdir()
    bundled.parent.parent.rmdir()

    for selected in INVALID_RUNTIME_SELECTORS:
        marker.write_text(selected + "\n")
        assert invoke(native_fixture, "runtime-path", resources, home) == "unavailable"


def test_backend_bootstrap_passes_its_listener_and_preserves_asgi(monkeypatch, tmp_path):
    """Run the bootstrap's real serve wiring with fake ASGI/server, no product start."""
    import asyncio
    import types

    import uvicorn

    spec = importlib.util.spec_from_file_location(
        "backend_host", NATIVE / "backend_host.py"
    )
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        address = held.getsockname()
        fromfd = socket.fromfd

        def inherited(fd, family, kind):
            assert fd == 0 and family == socket.AF_INET and kind == socket.SOCK_STREAM
            return fromfd(held.fileno(), family, kind)

        delegated = []

        async def app(scope, receive, send):
            delegated.append(scope["path"])

        class Server:
            def __init__(self, config):
                self.config = config

            def run(self, *, sockets):
                assert len(sockets) == 1 and sockets[0].getsockname() == address
                assert self.config.host == address[0] and self.config.port == address[1]
                messages = []

                async def send(message):
                    messages.append(message)

                async def probe():
                    await self.config.app(
                        {"type": "http", "path": "/_native/ready"}, None, send
                    )
                    await self.config.app(
                        {"type": "http", "path": "/dashboard"}, None, send
                    )

                asyncio.run(probe())
                assert messages[0]["status"] == 200
                assert json.loads(messages[1]["body"]) == {
                    "nonce": "fresh-fixture",
                    "pid": os.getpid(),
                }

        monkeypatch.setattr(socket, "fromfd", inherited)
        monkeypatch.setattr(uvicorn, "Server", Server)
        monkeypatch.setitem(
            sys.modules, "tollgate.server_v1", types.SimpleNamespace(app=app)
        )
        monkeypatch.setattr(sys, "argv", ["backend_host.py", "--serve-inherited"])
        monkeypatch.setattr(sys, "path", list(sys.path))
        monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path / "own-data"))
        monkeypatch.setenv("TOLLGATE_NATIVE_NONCE", "fresh-fixture")
        bootstrap.main()
        assert delegated == ["/dashboard"]


@pytest.fixture
def staged_backend(tmp_path):
    backend = tmp_path / "backend"
    shutil.copytree(ROOT / "src/tollgate", backend / "src/tollgate")
    runtime = tmp_path / "runtime/bin/python3.14"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
    runtime.chmod(0o700)
    return shutil.copy2(NATIVE / "backend_host.py", backend)


@contextmanager
def native_backend(script, data):
    nonce = secrets.token_hex(16)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address = listener.getsockname()
        origin = f"http://{address[0]}:{address[1]}"
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", str(script), "--serve-inherited"],
            stdin=listener,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={
                "TOLLGATE_HOME": str(data),
                "TOLLGATE_REQUIRE_AUTH": "1",
                "TOLLGATE_NATIVE_NONCE": nonce,
            },
        )
    try:
        with httpx.Client(base_url=origin, timeout=3, trust_env=False) as client:
            yield process, client, nonce
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            assert probe.connect_ex(address) != 0


def native_ready(process, client, nonce):
    readiness_url = str(client.base_url).rstrip("/") + "/_native/ready"
    deadline = time.monotonic() + 12
    while True:
        assert process.poll() is None, "Owned TollGate bootstrap exited before readiness"
        try:
            readiness = client.get("/_native/ready", timeout=0.5)
            break
        except httpx.TransportError:
            if time.monotonic() >= deadline:
                pytest.fail("Owned TollGate bootstrap did not become ready")
            time.sleep(0.05)
    assert str(readiness.url) == readiness_url and readiness.status_code == 200
    assert readiness.json() == {"nonce": nonce, "pid": process.pid}
    assert process.poll() is None
    return readiness


@pytest.mark.skipif(os.name != "posix", reason="Native bootstrap needs an inherited POSIX socket")
def test_native_inherited_backend_binds_tollgate_origin_and_preserves_auth(
    staged_backend, tmp_path, monkeypatch
):
    from tollgate import consumers

    data = tmp_path / "tollgate-data"
    monkeypatch.setenv("TOLLGATE_HOME", str(data))
    monkeypatch.setenv("TOLLGATE_REQUIRE_AUTH", "1")
    account = consumers.add_consumer("family-fixture", admin=False)
    assert account["ok"]
    credential = f"family-fixture:{account['secret']}"
    consumers.clear_cache()

    with native_backend(staged_backend, data) as (process, client, nonce):
        assert credential not in native_ready(process, client, nonce).text

        dashboard = client.get("/dashboard?embed=1")
        assert str(dashboard.url) == str(client.base_url).rstrip("/") + "/dashboard?embed=1"
        assert dashboard.status_code == 200
        assert dashboard.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert dashboard.headers["x-frame-options"] == "DENY"
        assert '<div class="embedded-toolbar">' in dashboard.text
        assert "__tgFamilySwitch" not in dashboard.text and credential not in dashboard.text

        assert client.get("/v1/control").status_code == 401
        protected = client.get("/v1/control", headers={"X-Consumer-Key": credential})
        assert protected.status_code == 200
        assert protected.json()["consumer"] == "family-fixture"
        foreign = client.options(
            "/v1/control",
            headers={
                "Origin": "http://127.0.0.1:8766",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-Consumer-Key",
            },
        )
        assert "access-control-allow-origin" not in foreign.headers


@pytest.mark.skipif(os.name != "posix", reason="Native bootstrap needs an inherited POSIX socket")
def test_only_one_native_backend_can_start_for_the_same_data(staged_backend, tmp_path):
    data = tmp_path / "shared"
    data.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(data, target_is_directory=True)

    with native_backend(staged_backend, data) as first:
        native_ready(*first)
        with native_backend(staged_backend, alias) as (competing, client, _):
            assert client.base_url != first[1].base_url
            try:
                assert competing.wait(timeout=5) == 75
            except subprocess.TimeoutExpired:
                pytest.fail("Second native backend did not reject the existing data lease")
        native_ready(*first)
        with native_backend(staged_backend, tmp_path / "independent") as separate:
            native_ready(*separate)
            assert separate[1].base_url != first[1].base_url
        first[0].kill()
        assert first[0].wait(timeout=5) < 0

    with native_backend(staged_backend, alias) as replacement:
        native_ready(*replacement)
        assert replacement[2] != first[2]


@contextmanager
def family_backend(native_fixture, staged_backend, data, *, pass_fds=()):
    resources = Path(staged_backend).parents[1]
    challenge = secrets.token_hex(16)
    process = subprocess.Popen(
        [str(native_fixture), "family-backend", challenge, str(resources)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        pass_fds=pass_fds,
        env={"TOLLGATE_HOME": str(data), "TOLLGATE_REQUIRE_AUTH": "1"},
    )
    try:
        descriptor = process.stdout.fileno()
        frame = bytearray()
        deadline = time.monotonic() + 20
        while not frame.endswith(b"\n"):
            readable, _, _ = select.select([descriptor], [], [], max(0, deadline - time.monotonic()))
            assert readable, "TollGate helper did not report a bounded startup receipt"
            chunk = os.read(descriptor, 1024 - len(frame))
            assert chunk and len(frame) + len(chunk) < 1024, "TollGate helper receipt missing or oversized"
            frame.extend(chunk)
        receipt = json.loads(frame)
        assert receipt["schema"] == "tollgate.family-backend.v1"
        assert receipt["challenge"] == challenge and receipt["helper_pid"] == process.pid
        yield process, receipt
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()


def family_origin(process, receipt):
    assert set(receipt) == {
        "schema", "challenge", "status", "helper_pid", "backend_pid", "backend_nonce", "origin",
    }
    assert receipt["status"] == "ready" and process.poll() is None
    origin = httpx.URL(receipt["origin"])
    assert origin.scheme == "http" and origin.host == "127.0.0.1" and origin.port
    assert str(origin) == f"http://127.0.0.1:{origin.port}"
    parent = subprocess.check_output(
        ["/bin/ps", "-p", str(receipt["backend_pid"]), "-o", "ppid="], text=True, timeout=2,
    )
    assert int(parent) == process.pid
    with httpx.Client(base_url=origin, timeout=3, trust_env=False) as client:
        ready = client.get("/_native/ready")
        assert ready.status_code == 200
        assert ready.json() == {"pid": receipt["backend_pid"], "nonce": receipt["backend_nonce"]}
        assert client.get("/v1/control").status_code == 401
    return origin.host, origin.port


def assert_family_listener_closed(address):
    deadline = time.monotonic() + 5
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(address) != 0:
                return
        assert time.monotonic() < deadline, "Own TollGate child kept serving after helper exit"
        time.sleep(0.05)


@pytest.mark.skipif(sys.platform != "darwin", reason="The product's native helper is macOS-only")
def test_family_helper_confirms_own_loopback_and_refuses_an_existing_writer(
    native_fixture, staged_backend, tmp_path
):
    data = tmp_path / "own-tollgate-data"
    with native_backend(staged_backend, data) as original:
        native_ready(*original)
        with family_backend(native_fixture, staged_backend, data) as (helper, receipt):
            assert set(receipt) == {"schema", "challenge", "status", "helper_pid"}
            assert receipt["status"] == "in_use" and helper.wait(timeout=3) == 75
        native_ready(*original)

    with family_backend(native_fixture, staged_backend, data) as (helper, receipt):
        address = family_origin(helper, receipt)
        helper.stdin.close()
        assert helper.wait(timeout=7) == 0
    assert_family_listener_closed(address)


@pytest.mark.skipif(sys.platform != "darwin", reason="The product's native helper is macOS-only")
@pytest.mark.parametrize("lose_helper", [False, True], ids=["host-eof", "helper-lost"])
def test_unresponsive_family_child_releases_its_listener_and_lease(
    native_fixture, staged_backend, tmp_path, lose_helper
):
    data = tmp_path / "own-tollgate-data"
    script = Path(staged_backend)
    original = script.read_text()
    descriptor_report = tmp_path / "backend-fds.json"
    term_report = tmp_path / "backend-term"
    fixture = f"""
    if sys.argv[1:] == ["--serve-inherited"]:
        import threading
        devnull = os.stat("/dev/null")
        descriptors = {{}}
        for name in os.listdir("/dev/fd"):
            fd = int(name)
            try:
                info = os.fstat(fd)
            except OSError:
                continue
            descriptors[fd] = "listener" if stat.S_ISSOCK(info.st_mode) else (
                "devnull" if stat.S_ISCHR(info.st_mode) and info.st_rdev == devnull.st_rdev else "other"
            )
        Path({str(descriptor_report)!r}).write_text(json.dumps(descriptors))
        import uvicorn
        def ignore_shutdown(_server, signum, _frame):
            Path({str(term_report)!r}).write_text(str(signum))
        uvicorn.Server.handle_exit = ignore_shutdown
        failsafe = threading.Timer(14, lambda: os._exit(99))
        failsafe.daemon = True
        failsafe.start()
"""
    script.write_text(original.replace('if __name__ == "__main__":\n', 'if __name__ == "__main__":\n' + fixture))
    with (tmp_path / "helper-only").open("w") as external:
        # Deliberately make an extra descriptor available to the helper.
        with family_backend(native_fixture, staged_backend, data, pass_fds=(external.fileno(),)) as (helper, receipt):
            address = family_origin(helper, receipt)
            assert json.loads(descriptor_report.read_text()) == {"0": "listener", "1": "devnull", "2": "devnull"}
            if lose_helper:
                helper.kill()
                assert helper.wait(timeout=3) < 0
            else:
                helper.stdin.close()
                assert helper.wait(timeout=6) == 0
    assert_family_listener_closed(address)
    assert term_report.read_text() == str(signal.SIGTERM.value)

    script.write_text(original)
    with native_backend(staged_backend, data) as reopened:
        native_ready(*reopened)


def test_magnet_store_protocol_native_fixture(tmp_path):
    """Magnet mode (work plan 7bb627e45ec3): shared-frame protocol of the native host."""
    if sys.platform != "darwin":
        pytest.skip("The Magnet store uses AppKit; the Cocoa host is macOS-only")
    if not shutil.which("swiftc"):
        pytest.fail("macOS acceptance requires swiftc")
    binary = tmp_path / "magnet-fixture"
    sources = [NATIVE / "FamilyWindowMagnet.swift", ROOT / "tests/fixtures/native_magnet/main.swift"]
    build = subprocess.run(
        ["swiftc", *map(str, sources), "-o", str(binary)], capture_output=True, text=True, timeout=240, check=False
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "OK", run.stdout + run.stderr


@pytest.mark.skipif(sys.platform != "darwin", reason="SwiftUI policy fixture")
def test_inherited_native_scopes(tmp_path):
    fixture = tmp_path / "main.swift"
    fixture.write_text("""
import Foundation
@main struct Test {
    @MainActor static func main() throws {
        let limits: Row = ["allowed_intents":["free_llm","llm"],"allowed_ops":["status","chat"]]
        let action = Change(title:"test",path:"config",body:["consumer_envelopes":["test":limits]],creating:true)
        for scope: Any in ["free_llm", ["free_llm"], ["free_llm", 1] as [Any]] {
            let defaults: Row = ["allowed_intents":scope,"allowed_ops":"status","max_calls_day":5]
            let config: Row = ["consumer_envelopes":["_default":defaults]]
            let result = try Desk.patch(action,config:["ok":true,"config":config])
            let row = result.body.obj("consumer_envelopes").obj("test")
            precondition(NSDictionary(dictionary:row).isEqual(to:defaults))
            var corrupt = config
            corrupt["_corrupt"] = true
            precondition((try? Desk.patch(action,config:["ok":true,"config":corrupt])) == nil)
        }
    }
}
""")
    binary = tmp_path / "scope"
    subprocess.run(["swiftc", "-parse-as-library", NATIVE / "FamilySwitch.swift", NATIVE / "NativeBackend.swift",
                    NATIVE / "Desk.swift", fixture, "-o", binary], check=True, timeout=240)
    subprocess.run([binary], check=True, timeout=30)


def test_native_help_matches_controls():
    import re
    guide = json.loads((NATIVE / "Help.json").read_text())
    entries = [item for group in guide["gruppen"] for item in group["eintraege"]]
    for entry in entries:
        assert all(entry[field].strip() for field in ("name", "zweck", "bedienung", "ergebnis"))
    names = {item["name"] for item in entries}
    for panel in ("Dashboard", "Kosten", "Verbrauch", "Budgets", "Vergleich", "Übersicht", "Agenten",
                  "Anbieter", "Belastbarkeit", "Audit", "Schleifentest", "Ausfall testen"):
        assert panel in names
    for filename in ("Workspace.swift", "Showbox.swift"):
        source = (NATIVE / filename).read_text()
        # A new button needs its own help, not just a hint on a later neighbour.
        for button in re.split(r"\bButton(?=[ (])", source)[1:]:
            assert ".help(" in "\n".join(button.splitlines()[:12]), button[:90]

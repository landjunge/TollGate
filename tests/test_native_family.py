"""Exercise the shipped native receipt, IPC and loopback bootstrap."""

import importlib.util
import json
import os
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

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


def test_builder_preserves_existing_candidate_and_refuses_production_paths(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "build_candidate", NATIVE / "build_candidate.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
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
    (resources / "runtime-python.txt").write_text(sys.executable + "\n")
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
    if not shutil.which("swiftc"):
        if sys.platform == "darwin":
            pytest.fail("macOS acceptance requires swiftc")
        pytest.skip("Swift fixture needs swiftc; Cocoa host is macOS-only")
    binary = tmp_path / "magnet-fixture"
    sources = [NATIVE / "FamilyWindowMagnet.swift", ROOT / "tests/fixtures/native_magnet/main.swift"]
    build = subprocess.run(
        ["swiftc", *map(str, sources), "-o", str(binary)], capture_output=True, text=True, timeout=240, check=False
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "OK", run.stdout + run.stderr

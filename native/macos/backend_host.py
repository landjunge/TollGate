"""Bundled sources + explicit existing Python prerequisite, NOT a bundled runtime.

--check imports only dependency modules; it never imports/starts TollGate or reads
its state. Serving is used only by the native host, on its inherited listener.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import signal
import socket
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

NATIVE_DATA_IN_USE = 75


def check_runtime():
    if sys.version_info < (3, 11):  # noqa: UP036 - external runtime prerequisite
        raise RuntimeError("Python 3.11+ is required")
    import fastapi  # noqa: F401
    import pydantic  # noqa: F401
    import uvicorn  # noqa: F401

    return {
        "python": sys.version.split()[0],
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in ("fastapi", "uvicorn", "pydantic")
        },
    }


@contextmanager
def native_data_lease(directory: Path):
    """Exclude a second native backend for this data directory until this child exits."""
    import fcntl

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / ".native-backend.lock"
    descriptor = os.open(
        path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600
    )
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise RuntimeError("Native backend lease file is not a private regular file")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(NATIVE_DATA_IN_USE) from None
        yield
    finally:
        # Leave one stable lock inode for later starts, including after a crash.
        os.close(descriptor)


def serve(listener, host, port, nonce, *, family_owned):
    import uvicorn

    from tollgate.server_v1 import app

    async def native_app(scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/_native/ready":
            payload = json.dumps({"nonce": nonce, "pid": os.getpid()}).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": payload})
        else:
            await app(scope, receive, send)

    config = uvicorn.Config(
        native_app, host=host, port=port, log_level="warning",
        timeout_graceful_shutdown=1 if family_owned else None,
    )
    uvicorn.Server(config).run(sockets=[listener])


def supervise_helper():
    parent = os.environ.get("TOLLGATE_NATIVE_HELPER_PID")
    if parent is None:
        return False
    pid = int(parent)
    if pid <= 1 or pid != os.getppid():
        raise RuntimeError("Native helper no longer owns this backend")
    import threading
    import time

    def watch():
        while os.getppid() == pid:
            time.sleep(0.2)
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(2)
        # Graceful shutdown may itself be stuck. This can only exit this process.
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
    return True


def main():
    if sys.argv[1:] == ["--check"]:
        print(json.dumps(check_runtime(), sort_keys=True))
        return
    if sys.argv[1:] != ["--serve-inherited"]:
        raise SystemExit("Expected --check or --serve-inherited")
    family_owned = supervise_helper()
    check_runtime()
    # Do not take any browser-supplied path/port/command. fd 0 belongs to this
    # exact native Process invocation; verify it before importing the product.
    with socket.fromfd(0, socket.AF_INET, socket.SOCK_STREAM) as listener:
        host, port = listener.getsockname()
        if (
            host != "127.0.0.1"
            or port <= 0
            or listener.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_STREAM
        ):
            raise RuntimeError("Native loopback listener required")
        # SO_ACCEPTCONN is not available via getsockopt on macOS. listen is
        # idempotent for the inherited TCP listener and never releases/rebinds it.
        listener.listen(128)
        nonce = os.environ["TOLLGATE_NATIVE_NONCE"]
        os.environ["HOST"], os.environ["PORT"] = host, str(port)
        sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

        from tollgate.paths import data_home, user_dir

        root = data_home()
        os.environ["TOLLGATE_HOME"] = str(root)
        with native_data_lease(user_dir(root)):
            serve(listener, host, port, nonce, family_owned=family_owned)


if __name__ == "__main__":
    main()

"""Check the signed archive's extracted tree against the single build's evidence."""

import hashlib
import json
import sys
from pathlib import Path

ICON_SHA256 = "b89fb85cfa4a0e9d6dcd432307adc9ef9063513283ec32fe416035ae8de57e7b"


def verify(app, evidence, reviewed_sha):
    expected = {
        "source_pin": reviewed_sha,
        "source_dirty": False,
        "architecture": "x86_64",
        "codesign_verified": True,
        "runtime_bundled": False,
        "runtime_python": "~/tollgate/.venv/bin/python",
        "icns_sha256": ICON_SHA256,
    }
    for key, value in expected.items():
        if evidence.get(key) != value:
            raise ValueError(f"Unexpected {key}")
    # Even an empty runtime directory overrides the Home selector in Swift.
    bundled = app / "Contents/Resources/runtime"
    if bundled.exists() or bundled.is_symlink():
        raise ValueError("Unexpected bundled runtime in Home archive")
    files = {}
    for path in sorted(app.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected symlink in archive")
        if path.is_file():
            files[str(path.relative_to(app))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    if evidence["files"] != [{"path": p, "sha256": h} for p, h in files.items()]:
        raise ValueError("Archive differs from the signed candidate")
    if files["Contents/Resources/TollGate.icns"] != ICON_SHA256:
        raise ValueError("Wrong Intel icon")
    if files["Contents/MacOS/TollGateHost"] != evidence["binary_sha256"]:
        raise ValueError("Host hash mismatch")
    runtime = app / "Contents/Resources/runtime-python.txt"
    if runtime.read_bytes() != (expected["runtime_python"] + "\n").encode():
        raise ValueError("Unexpected runtime selector")
    # Keep runner paths and raw codesign diagnostics outside the uploaded proof.
    return {
        **expected,
        "binary_sha256": evidence["binary_sha256"],
        "files": evidence["files"],
    }


if __name__ == "__main__":
    bundle, report, pin = sys.argv[1:]
    print(
        json.dumps(
            verify(Path(bundle), json.loads(Path(report).read_text()), pin), indent=2
        )
    )

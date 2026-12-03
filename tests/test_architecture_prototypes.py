"""A07: gate for the architecture prototypes (docs/architecture/*_prototype.py).

Each prototype is run as a subprocess from the repo root (no network, no real keys) and its
verdict is read from exit code and output. A prototype that silently stops asserting fails here.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src")}


def run(script: str, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, script], cwd=ROOT, env=ENV, capture_output=True,
                          text=True, timeout=timeout)


def test_a01_provider_db_loads_versions_and_feeds_delta():
    r = run("docs/architecture/provider_db_prototype.py")
    assert r.returncode == 0, r.stderr[-800:]
    assert "fk errors: []" in r.stdout
    assert re.search(r"delta since 1: \[\(2, 'price'", r.stdout) and "delta since 2: []" in r.stdout


def test_a02_adapter_v2_all_registry_providers_conform():
    r = run("docs/architecture/adapter_v2_prototype.py")
    assert r.returncode == 0, r.stderr[-800:]
    assert "adapters failing: 0" in r.stdout


def test_a03_hausmeister_pipeline():
    r = run("docs/architecture/hausmeister_prototype.py")
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert "FAILED: none" in r.stdout


def test_a04_sync_all_checks_ok():
    r = run("docs/architecture/sync_prototype.py")
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert len(re.findall(r"\bOK\b", r.stdout)) >= 12 and "FAIL" not in r.stdout


@pytest.mark.parametrize("script,expected", [("security_prototype.py", 11), ("integration_prototype.py", 11)])
def test_a05_a06_pass_lines(script, expected):
    r = run(f"docs/architecture/{script}")
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert "FAIL" not in r.stdout
    assert len(re.findall(r"^PASS ", r.stdout, re.M)) == expected


def test_r05_provider_dataset_quality():
    pytest.importorskip("jsonschema")
    r = run("docs/research/qc_providers.py")
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]

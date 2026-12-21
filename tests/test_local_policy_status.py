"""Accounting policy readback on an isolated store."""

import pytest
from pydantic import ValidationError

from tollgate import mcp_accounting as api
from tollgate.accounting import db


def test_policy_snapshot_is_read_only(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(db, "db_path", lambda root=None: path)
    assert api.budget_status() == {"initialized": False, "policies": []}
    with pytest.raises(ValidationError):
        api.set_budget_policy(scope="account", limit_microusd=1)
    assert not path.exists()
    api.set_budget_policy(scope="global", limit_microusd=0, warn_ratio=0.5, mode="hard")
    before = path.read_bytes()
    snapshot = api.budget_status()
    assert snapshot["policies"][0]["warn_ratio"] == 0.5
    assert snapshot["policies"][0]["stop"] is True
    assert snapshot == api.budget_status()
    assert path.read_bytes() == before

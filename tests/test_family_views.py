from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient

from tollgate.app_config import config_path
from tollgate.consumers import add_consumer, clear_cache, consumers_path
from tollgate.paths import user_dir
from tollgate.server_v1 import app
from tollgate.usage_ledger import usage_path


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    for key in (
        "TOLLGATE_CONSUMERS",
        "TOLLGATE_CONFIG",
        "GNOM_KEYS_CONFIG",
        "TOLLGATE_REQUIRE_AUTH",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    clear_cache()
    return tmp_path


def _account(name: str, *, admin: bool = False, label: str = "") -> dict[str, str]:
    result = add_consumer(name, admin=admin, label=label)
    assert result["ok"]
    return {"X-Consumer-Key": f"{name}:{result['secret']}"}


def _set(client, headers, name, marker, selected=True):
    return client.put(
        f"/v1/family/markers/{name}/{marker}",
        headers=headers,
        json={"selected": selected},
    )


def _view(client, headers, marker="K1"):
    return client.get(f"/v1/family/views/{marker}", headers=headers)


def test_family_markers_filter_after_authorization_and_keep_source_data(workspace):
    alice = _account("alice")
    bob = _account("bob")
    desk = _account("desk", admin=True)
    config_path().write_text(
        json.dumps(
            {
                "consumer_envelopes": {
                    "alice": {
                        "max_usd_day": 10,
                        "allowed_providers": ["deepseek", "openrouter"],
                        "blocked_providers": ["openrouter"],
                    },
                    "bob": {"max_usd_day": 42},
                }
            }
        )
    )
    usage_path().write_text(
        json.dumps(
            {
                "day": date.today().isoformat(),
                "updated_at": "2026-12-02T18:00:00+00:00",
                "consumers": {
                    "alice": {
                        "usd": 3.2,
                        "calls": 4,
                        "tokens": 100,
                        "private": "do-not-export",
                    },
                    "bob": {"usd": 34.0, "calls": 11},
                },
                "providers": {"deepseek": {"usd": 37.2}},
            }
        )
    )
    originals = {
        path: path.read_bytes()
        for path in (config_path(), usage_path(), consumers_path())
    }
    marker_file = user_dir() / "family_markers.json"
    with TestClient(app) as client:
        assert _view(client, {}).status_code == 401
        assert _view(client, alice).json()["accounts"] == []
        assert not marker_file.exists()
        assert _set(client, alice, "bob", "K1").status_code == 404
        assert _set(client, desk, "missing", "K1").status_code == 404
        assert _set(client, alice, "alice", "K4").status_code == 422
        assert _set(client, alice, "alice", "K1", "true").status_code == 422
        assert _set(client, alice, "alice", "K1").json()["markers"] == ["K1"]
        assert _set(client, alice, "alice", "K3").json()["markers"] == ["K1", "K3"]
        assert _set(client, desk, "bob", "K1").json()["markers"] == ["K1"]
        assert sorted(row["id"] for row in _view(client, desk).json()["accounts"]) == [
            "alice",
            "bob",
        ]
        alias = {
            "X-Consumer-Key": alice["X-Consumer-Key"].replace("alice:", "desk:", 1)
        }
        response = _view(client, alias)
        assert response.headers["Cache-Control"] == "no-store"
        assert "do-not-export" not in response.text and "37.2" not in response.text
        result = response.json()
        assert (result["schema"], result["marker"]) == (
            "tollgate.family-budget.v1",
            "K1",
        )
        (row,) = result["accounts"]
        assert row["id"] == "alice"
        assert row["usage"]["usd"] == 3.2 and row["usage"]["status"] == "ledger"
        assert row["limits"]["max_usd_day"] == 10 and row["budget_remaining_usd"] == 6.8
        (provider,) = row["providers"]
        assert provider["id"] == "deepseek"
        assert provider["balance"] is None
        assert row["provider_balance_status"] == "unavailable"
        assert provider["rates"]["status"] == "estimate"
        assert provider["rates"]["currency"] == "USD"
    with TestClient(app) as client:
        marker_response = client.get("/v1/family/markers", headers=alice).json()
        assert marker_response["accounts"] == [
            {"id": "alice", "label": "alice", "markers": ["K1", "K3"]}
        ]
        assert _set(client, alice, "alice", "K1", False).json()["markers"] == ["K3"]
        assert _view(client, alice).json()["accounts"] == []
        assert len(_view(client, bob).json()["accounts"]) == 1
        assert _set(client, alice, "alice", "K1", False).json()["markers"] == ["K3"]
    assert all(path.read_bytes() == value for path, value in originals.items())
    assert marker_file.stat().st_mode & 0o077 == 0


def test_disabled_and_open_consumer_fail_closed_without_writing(workspace):
    marker_file = user_dir() / "family_markers.json"
    with TestClient(app) as client:
        assert _view(client, {}).status_code == 401
        assert _set(client, {}, "desk", "K1").status_code == 401
        assert not marker_file.exists()
        user = _account("put-to-sleep")
        desk = _account("desk", admin=True)
        assert _set(client, user, "put-to-sleep", "K1").status_code == 200
        marks = marker_file.read_bytes()
        conf = json.loads(consumers_path().read_text())
        conf["consumers"][0]["enabled"] = False
        consumers_path().write_text(json.dumps(conf))
        clear_cache()
        assert _view(client, user).status_code == 401
        assert _set(client, desk, "put-to-sleep", "K2").status_code == 404
        assert _view(client, desk).json()["accounts"] == []
        assert marker_file.read_bytes() == marks


def test_parallel_marker_updates_preserve_both_memberships(workspace):
    viewer = _account("desk")
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as workers:
        one = workers.submit(_set, client, viewer, "desk", "K1")
        two = workers.submit(_set, client, viewer, "desk", "K2")
        assert one.result().status_code == two.result().status_code == 200
        account = client.get("/v1/family/markers", headers=viewer).json()["accounts"][0]
        assert account["markers"] == ["K1", "K2"]


def test_no_live_probes_no_read_writes_and_stale_or_corrupt_usage(
    workspace, monkeypatch
):
    user = _account("alice")
    monkeypatch.setattr(
        "tollgate.service.KeysService.inventory",
        lambda *_a, **_kw: pytest.fail(
            "The Family view must not query a live provider inventory"
        ),
    )
    with TestClient(app) as client:
        assert _set(client, user, "alice", "K1").status_code == 200
        (row,) = _view(client, user).json()["accounts"]
        assert row["usage"]["status"] == "no_data"
        assert not config_path().exists() and not usage_path().exists()
        for data, state in (
            (b'{"day":"1900-01-01","consumers":{"alice":{"usd":7}}}', "stale"),
            (b"{broken", "unavailable"),
        ):
            usage_path().write_bytes(data)
            (row,) = _view(client, user).json()["accounts"]
            assert row["usage"]["status"] == state and row["usage"]["usd"] is None
            assert row["budget_remaining_usd"] is None
            assert usage_path().read_bytes() == data
            assert not usage_path().with_name("keys_usage.json.lock").exists()
        bad_marks = b'{"version":1,"accounts":{"alice":["K1","K1"]}}'
        path = user_dir() / "family_markers.json"
        path.write_bytes(bad_marks)
        assert _view(client, user).status_code == 503
        assert _set(client, user, "alice", "K3").status_code == 503
        assert path.read_bytes() == bad_marks


def test_caches_and_markers_stay_in_the_exact_active_workspace(workspace, monkeypatch):
    roots = [workspace / "first", workspace / "second"]
    auth = []
    timestamp = (1_800_000_000_000_000_000,) * 2
    with TestClient(app) as client:
        for index, root in enumerate(roots):
            monkeypatch.setenv("TOLLGATE_HOME", str(root))
            auth.append(_account("desk", admin=True))
            assert _set(client, auth[index], "desk", "K1").status_code == 200
            config_path().write_text(
                json.dumps({"consumer_envelopes": {"desk": {"max_usd_day": 5 + index}}})
            )
            for path in (consumers_path(), config_path()):
                os.utime(path, ns=timestamp)
        for index, root in enumerate([*roots, roots[0]]):
            selected = index % 2
            monkeypatch.setenv("TOLLGATE_HOME", str(root))
            assert _view(client, auth[1 - selected]).status_code == 401
            (row,) = _view(client, auth[selected]).json()["accounts"]
            assert row["id"] == "desk" and row["limits"]["max_usd_day"] == 5 + selected


def test_original_dashboard_contains_marker_controls_without_duplicate_embed_panel(
    workspace,
):
    with TestClient(app) as client:
        original = client.get("/dashboard?lang=de")
        embedded = client.get("/dashboard?embed=1&lang=de")
        assert 'id="familyMarkerPanel"' in original.text
        assert "In KiraBridge anzeigen" in original.text
        assert 'id="familyMarkerPanel"' not in embedded.text
        assert embedded.headers["X-Frame-Options"] == "DENY"

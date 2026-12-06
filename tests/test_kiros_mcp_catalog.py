"""Read-only MCP projection of TollGate's existing tollgate.kiros.v1 K03 catalogue."""

import datetime
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tollgate.providerdb import client, importer

DATA = Path(__file__).resolve().parent.parent / "docs" / "research" / "providers"


@pytest.fixture
def catalogue_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TOLLGATE_HOME", str(tmp_path))
    db = client.open_local()
    importer.import_dataset(db, importer.load_files(DATA))
    db.execute(
        "UPDATE sync_state SET last_ok_at=?, epoch='test-epoch', rev=?",
        (datetime.datetime.now(datetime.timezone.utc).isoformat(), db.execute(
            "SELECT COALESCE(MAX(rev_id),0) FROM revision"
        ).fetchone()[0]),
    )
    db.close()
    return tmp_path


def _call(arguments):
    from tollgate.mcp_tools import mcp_call

    result = mcp_call("keys_kiros_capabilities", arguments)
    assert result["ok"] is True, result
    return result["result"]


def test_mcp_tool_is_read_only_and_uses_the_versioned_kiros_contract(catalogue_home):
    from tollgate.mcp_tools import mcp_tools_list

    tool = next(
        tool
        for tool in mcp_tools_list()["tools"]
        if tool["name"] == "keys_kiros_capabilities"
    )
    assert tool["annotations"]["readOnlyHint"] is True
    assert tool["annotations"]["destructiveHint"] is False

    result = _call({"need": ["text", "tools"], "provider": "openrouter", "limit": 5})
    assert result["contract"] == "tollgate.kiros.v1"
    assert result["need"] == ["text", "tools"]
    assert result["catalog_revision"]["revision"] > 0
    assert result["sync"]["synced"] is True
    assert result["matches"]
    assert all(
        {"text", "tools"} <= set(item["capabilities"])
        for item in result["matches"]
    )
    assert all(
        {price["component"] for price in item["prices"]} >= {"input", "output"}
        for item in result["matches"]
    )
    assert "api_key" not in str(result).lower()
    assert "secret" not in str(result).lower()


def test_mcp_catalog_pages_are_stable_and_observe_the_providerdb_revision(catalogue_home):
    from tollgate.providerdb import store

    db = client.open_local()
    start_revision = store.current_rev(db)
    db.close()

    first = _call({"provider": "openrouter", "need": ["text"], "offset": 0, "limit": 5})
    second = _call({"provider": "openrouter", "need": ["text"], "offset": 5, "limit": 5})

    first_ids = {item["model"] for item in first["matches"]}
    second_ids = {item["model"] for item in second["matches"]}
    assert len(first["matches"]) == 5
    assert len(second["matches"]) == 5
    assert first_ids.isdisjoint(second_ids)
    assert first["catalog_revision"]["revision"] == start_revision
    assert second["catalog_revision"] == first["catalog_revision"]
    assert first["next_offset"] == 5 and second["next_offset"] == 10


def test_mcp_catalog_keeps_unknown_capabilities_separate(catalogue_home):
    db = client.open_local()
    row = db.execute(
        "SELECT model_id FROM model WHERE provider_id='openrouter' ORDER BY model_id LIMIT 1"
    ).fetchone()
    assert row is not None
    db.execute(
        "UPDATE model SET capabilities=NULL WHERE provider_id='openrouter' AND model_id=?",
        (row["model_id"],),
    )
    db.close()

    result = _call({"provider": "openrouter", "need": ["text"], "limit": 20})
    assert any(item["model"] == row["model_id"] for item in result["unknown_capabilities"])
    assert not any(item["model"] == row["model_id"] for item in result["matches"])
    assert result["requested_limit"] == 20
    assert result["limit"] <= 20
    assert result["next_offset"] == result["limit"]


def test_mcp_catalog_can_validate_an_exact_client_candidate_set(catalogue_home):
    db = client.open_local()
    row = db.execute(
        "SELECT model_id FROM v_model WHERE provider_id='openrouter' ORDER BY model_id LIMIT 1"
    ).fetchone()
    db.close()
    assert row is not None

    result = _call(
        {
            "provider": "openrouter",
            "model_ids": [row["model_id"], "not-in-tollgate"],
            "need": ["text"],
        }
    )
    assert [item["model"] for item in result["matches"]] == [row["model_id"]]
    assert result["requested_model_ids"] == sorted([row["model_id"], "not-in-tollgate"])
    assert result["missing_model_ids"] == ["not-in-tollgate"]


def test_stdio_mcp_discovery_and_call_use_the_same_central_k03_catalog(catalogue_home):
    from tollgate.mcp import dispatch

    listed = dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tool = next(
        item
        for item in listed["result"]["tools"]
        if item["name"] == "keys_kiros_capabilities"
    )
    assert tool["annotations"]["readOnlyHint"] is True
    assert tool["inputSchema"]["properties"]["limit"]["maximum"] == 20
    resources = dispatch({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
    assert isinstance(resources["result"]["resources"], list)

    called = dispatch(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": tool["name"],
                "arguments": {"provider": "openrouter", "need": ["text"], "limit": 3},
            },
        }
    )
    assert called["result"]["isError"] is False
    envelope = json.loads(called["result"]["content"][0]["text"])
    assert envelope["result"]["contract"] == "tollgate.kiros.v1"
    assert len(envelope["result"]["matches"]) == 3


def test_catalog_only_stdio_process_discovers_and_calls_tollgate_models(catalogue_home):
    source = Path(__file__).resolve().parent.parent
    env = {
        "HOME": str(catalogue_home.parent),
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(source / "src"),
        "TOLLGATE_HOME": str(catalogue_home),
    }
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "keys_kiros_capabilities",
                "arguments": {"provider": "openrouter", "need": ["text"], "limit": 3},
            },
        },
    ]
    wire = b""
    for request in requests:
        body = json.dumps(request).encode()
        wire += body + b"\n"

    process = subprocess.Popen(
        [sys.executable, "-m", "tollgate", "--catalog-only"],
        cwd=source,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    stdout, stderr = process.communicate(wire, timeout=10)
    assert process.returncode == 0, stderr.decode(errors="replace")

    response_lines = stdout.splitlines()
    responses = [json.loads(line) for line in response_lines]
    assert [response["id"] for response in responses] == [1, 2, 3]
    assert responses[0]["result"]["serverInfo"]["name"] == "tollgate-catalog"
    assert [tool["name"] for tool in responses[1]["result"]["tools"]] == [
        "keys_kiros_capabilities"
    ]
    call = responses[2]["result"]
    assert call["isError"] is False
    result = json.loads(call["content"][0]["text"])["result"]
    assert result["contract"] == "tollgate.kiros.v1"
    assert len(result["matches"]) == 3


def test_catalog_reader_is_sqlite_read_only_and_does_not_create_missing_data(tmp_path):
    from tollgate.providerdb import client

    missing_root = tmp_path / "missing"
    with pytest.raises(client.SyncConfigError, match="not initialized"):
        client.open_local_readonly(missing_root)
    assert not client.local_db_path(missing_root).exists()

    db = client.open_local(root=tmp_path)
    importer.import_dataset(db, importer.load_files(DATA))
    db.close()
    readonly = client.open_local_readonly(tmp_path)
    try:
        assert readonly.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            readonly.execute("UPDATE model SET status='changed' WHERE 0")
    finally:
        readonly.close()


def test_catalog_only_mode_exposes_only_the_read_only_catalog(catalogue_home):
    from tollgate.mcp import CATALOG_ONLY_MODE_VERSION, dispatch

    assert CATALOG_ONLY_MODE_VERSION == 1
    initialized = dispatch(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        catalog_only=True,
    )
    assert initialized["result"]["serverInfo"]["name"] == "tollgate-catalog"
    listed = dispatch(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        catalog_only=True,
    )
    assert [item["name"] for item in listed["result"]["tools"]] == [
        "keys_kiros_capabilities"
    ]
    denied = dispatch(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "keys_zen_chat", "arguments": {}},
        },
        catalog_only=True,
    )
    assert denied["result"]["isError"] is True
    resources = dispatch(
        {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},
        catalog_only=True,
    )
    assert resources["result"]["resources"] == []


def test_tollgate_mcp_cli_forwards_catalog_only_mode(monkeypatch):
    from tollgate import cli, mcp

    calls = []
    monkeypatch.setattr(mcp, "main", lambda argv=None: calls.append(argv))
    cli.main(["mcp", "--catalog-only"])
    cli.main(["mcp"])
    assert calls == [["--catalog-only"], []]


@pytest.mark.parametrize(
    "arguments",
    [
        {"need": "text"},
        {"need": [""]},
        {"provider": 12},
        {"min_context": True},
        {"offset": -1},
        {"limit": 21},
    ],
)
def test_mcp_catalog_rejects_invalid_arguments(catalogue_home, arguments):
    from tollgate.mcp_tools import mcp_call

    result = mcp_call("keys_kiros_capabilities", arguments)
    assert result["ok"] is False
    assert result["isError"] is True

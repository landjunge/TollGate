import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys

import pytest


def encode(message, framed):
    body = json.dumps(message).encode()
    if framed:
        return f"Content-Length: {len(body)}\r\n\r\n".encode() + body
    return body + b"\n"


def decode(output, framed):
    if not framed:
        return [json.loads(line) for line in output.splitlines()]

    messages = []
    while output:
        header, output = output.split(b"\r\n\r\n", 1)
        size = int(header.removeprefix(b"Content-Length: "))
        messages.append(json.loads(output[:size]))
        output = output[size:]
    return messages


def call_stdio(tmp_path, requests, *, framed=False):
    source = Path(__file__).resolve().parents[1] / "src"
    env = {
        "PATH": os.defpath,
        "HOME": str(tmp_path),
        "TOLLGATE_HOME": str(tmp_path),
        "PYTHONPATH": str(source),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [sys.executable, "-m", "tollgate"],
        input=b"".join(encode({"jsonrpc": "2.0", **request}, framed) for request in requests),
        capture_output=True,
        check=True,
        cwd=tmp_path,
        env=env,
        timeout=30,
    )
    return decode(result.stdout, framed)


@pytest.mark.parametrize("framed", [False, True])
def test_stdio_discovery_and_tool_call_match_the_transport(tmp_path, framed):
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "resources/list"},
        {"id": 4, "method": "tools/call", "params": {"name": "keys_research", "arguments": {}}},
    ]
    responses = call_stdio(tmp_path, requests, framed=framed)
    assert [response["id"] for response in responses] == [1, 2, 3, 4]
    assert responses[0]["result"]["protocolVersion"] == "2024-11-05"
    tools = responses[1]["result"]["tools"]
    by_name = {tool["name"]: tool for tool in tools}
    assert by_name.keys() >= {"keys_desk_status", "keys_research", "keys_accounting_budget_status",
                              "keys_accounting_budget_set_policy"}
    assert by_name["keys_accounting_budget_status"]["annotations"]["readOnlyHint"] is True
    assert by_name["keys_accounting_budget_set_policy"]["annotations"]["readOnlyHint"] is False
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)
    resources = responses[2]["result"]["resources"]
    assert "keys://app/usage" in {resource["uri"] for resource in resources}
    assert responses[3]["result"]["isError"] is False



def call_tool(tmp_path, name, arguments=None):
    response, = call_stdio(tmp_path, [{
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }])
    result = response["result"]
    value = result["content"][0]["text"]
    return result["isError"], value if result["isError"] else json.loads(value)["result"]


def test_local_accounting_policy_persists_across_connections(tmp_path):
    status = "keys_accounting_budget_status"
    set_policy = "keys_accounting_budget_set_policy"
    database = tmp_path / "User" / "accounting.db"
    assert call_tool(tmp_path, status) == (False, {"initialized": False, "policies": []})
    assert not database.exists()
    assert call_tool(tmp_path, set_policy, {"scope": "global", "limit_microusd": True})[0]
    assert call_tool(tmp_path, set_policy, {
        "scope": "provider", "limit_microusd": 1000,
    })[0]
    assert not database.exists()

    error, receipt = call_tool(tmp_path, set_policy, {
        "scope": "global", "limit_microusd": 0, "mode": "hard", "warn_ratio": 0.9,
    })
    assert not error
    error, value = call_tool(tmp_path, status)
    assert not error
    policy, = value["policies"]
    assert policy["policy_id"] == receipt["policy_id"]
    assert policy["limit_microusd"] == 0
    assert policy["warn_ratio"] == 0.9
    assert policy["stop"] is True
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM budget_alert").fetchone()[0] == 0


def test_invalid_freeze_action_cannot_thaw_admission(tmp_path):
    assert call_tool(tmp_path, "keys_freeze", {"action": "on"})[1]["frozen"] is True
    assert call_tool(tmp_path, "keys_freeze", {"action": "onn"})[0]
    assert call_tool(tmp_path, "keys_freeze")[1]["frozen"] is True
    assert call_tool(tmp_path, "keys_freeze", {"action": "off"})[1]["frozen"] is False



def test_local_accounting_tools_stay_out_of_the_shared_registry():
    from tollgate.mcp_tools import mcp_call, mcp_tool_handlers, mcp_tools_list

    name = "keys_accounting_budget_set_policy"
    assert name not in {tool["name"] for tool in mcp_tools_list()["tools"]}
    assert name not in mcp_tool_handlers()
    assert mcp_call(name, {"scope": "global", "limit_microusd": 1})["isError"] is True

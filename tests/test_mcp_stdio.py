import json
import os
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


@pytest.mark.parametrize("framed", [False, True])
def test_stdio_discovery_and_tool_call_match_the_transport(tmp_path, framed):
    source = Path(__file__).resolve().parents[1] / "src"
    env = {
        "PATH": os.defpath,
        "HOME": str(tmp_path),
        "TOLLGATE_HOME": str(tmp_path),
        "PYTHONPATH": str(source),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "resources/list"},
        {"id": 4, "method": "tools/call", "params": {"name": "keys_research", "arguments": {}}},
    ]
    result = subprocess.run(
        [sys.executable, "-m", "tollgate"],
        input=b"".join(encode({"jsonrpc": "2.0", **request}, framed) for request in requests),
        capture_output=True,
        check=True,
        cwd=tmp_path,
        env=env,
        timeout=30,
    )
    responses = decode(result.stdout, framed)
    assert [response["id"] for response in responses] == [1, 2, 3, 4]
    assert responses[0]["result"]["protocolVersion"] == "2024-11-05"
    tools = responses[1]["result"]["tools"]
    assert {tool["name"] for tool in tools} >= {"keys_desk_status", "keys_research"}
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)
    resources = responses[2]["result"]["resources"]
    assert "keys://app/usage" in {resource["uri"] for resource in resources}
    assert responses[3]["result"]["isError"] is False

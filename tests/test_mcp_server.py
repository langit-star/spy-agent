"""Tests for the minimal MCP stdio server (no network, no real client)."""

import io
import json
from unittest import mock

import agent_reach.mcp_server as mcp


def _rpc(method, params=None, msg_id=1):
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}


def test_initialize():
    resp = mcp.handle_message(_rpc("initialize", {"protocolVersion": "2024-11-05"}, msg_id=1))
    assert resp["result"]["protocolVersion"] == "2024-11-05"
    assert resp["result"]["capabilities"] == {"tools": {}}
    assert resp["result"]["serverInfo"]["name"] == "spy-agent"


def test_notifications_return_none():
    assert mcp.handle_message({"method": "notifications/initialized"}) is None
    assert mcp.handle_message({"method": "notifications/cancelled", "id": 5}) is None


def test_ping():
    resp = mcp.handle_message(_rpc("ping", msg_id=9))
    assert resp["id"] == 9
    assert resp["result"] == {}


def test_tools_list_has_expected_tools():
    resp = mcp.handle_message(_rpc("tools/list", msg_id=2))
    names = {t["name"] for t in resp["result"]["tools"]}
    assert names == {"search", "read", "diff", "list_channels", "list_saved", "run_saved"}
    # each tool declares an inputSchema
    for tool in resp["result"]["tools"]:
        assert "inputSchema" in tool


def test_tools_call_search(monkeypatch):
    fake = {"ok": True, "items": [{"title": "A", "url": "https://x/y", "source": "github"}]}
    monkeypatch.setattr(mcp, "search_unified", lambda *a, **k: fake)
    resp = mcp.handle_message(_rpc("tools/call", {"name": "search", "arguments": {"query": "ai"}}, msg_id=3))
    content = resp["result"]["content"][0]["text"]
    assert json.loads(content) == fake


def test_tools_call_diff(monkeypatch):
    summary = {"summary": {"added": 1, "removed": 0, "changed": 0, "unchanged": 2}}
    monkeypatch.setattr(mcp, "compare_snapshots", lambda *a, **k: summary)
    resp = mcp.handle_message(
        _rpc("tools/call", {"name": "diff", "arguments": {"before": "a.json", "after": "b.json"}}, msg_id=4)
    )
    assert json.loads(resp["result"]["content"][0]["text"]) == summary


def test_tools_call_read(monkeypatch):
    envelope = {"ok": True, "channel": "web", "action": "read", "items": [{"title": "P", "url": "https://e/x"}]}
    monkeypatch.setattr(mcp, "_dispatch_read", lambda target, timeout=30: envelope)
    resp = mcp.handle_message(
        _rpc("tools/call", {"name": "read", "arguments": {"target": "https://e/x"}}, msg_id=5)
    )
    assert json.loads(resp["result"]["content"][0]["text"]) == envelope


def test_tools_call_unknown_tool():
    resp = mcp.handle_message(_rpc("tools/call", {"name": "nope", "arguments": {}}, msg_id=6))
    assert resp.get("error", {}).get("code") == -32601


def test_serve_loop_reads_newline_delimited(monkeypatch, capsys):
    captured = io.StringIO()
    monkeypatch.setattr(mcp, "search_unified", lambda *a, **k: {"ok": True})
    stdin = io.StringIO(
        json.dumps(_rpc("initialize", {"protocolVersion": "2024-11-05"}, msg_id=1)) + "\n"
        + json.dumps({"method": "notifications/initialized"}) + "\n"
        + json.dumps(_rpc("tools/list", msg_id=2)) + "\n"
    )
    mcp.serve(in_stream=stdin, out_stream=captured)
    lines = [json.loads(ln) for ln in captured.getvalue().splitlines() if ln.strip()]
    # initialize + tools/list produce responses; the notification produces none
    assert {r["id"] for r in lines} == {1, 2}
    assert any(r["id"] == 2 and "tools" in r["result"] for r in lines)

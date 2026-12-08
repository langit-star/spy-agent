"""Minimal MCP server (stdio transport) exposing Spy Agent as agent tools.

This implements the Model Context Protocol over the stdio transport using only
the standard library, so it works with any MCP client (Claude Desktop, Claude
Code, Cursor, Cline, Zed, …) without adding a dependency or a hosting service.

Only JSON-RPC frames are ever written to stdout; everything else goes to stderr
so the protocol stream stays clean.

Tools exposed:
  - search       cross-channel search -> one diffable snapshot
  - read         read a URL through the matching channel
  - diff         compare two saved snapshots offline
  - list_channels  list available channels and their actions
  - list_saved   list saved searches
  - run_saved    re-run a saved search by id
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent_reach.channels import get_all_channels
from agent_reach.runtime.dispatch import DEFAULT_TIMEOUT, find_action, run_action
from agent_reach.unified_search import search_unified
from agent_reach.snapshot_diff import SnapshotError, compare_snapshots
from agent_reach.runtime.result import BAD_INPUT

SERVER_INFO = {"name": "spy-agent", "version": "0.1.0"}
# Echo the client's protocol version; 2024-11-05 is the widely deployed baseline.
SUPPORTED_PROTOCOL = "2024-11-05"


def _text_block(text: str) -> Dict[str, Any]:
    return {"type": "text", "text": text}


def _ok_result(payload: Any) -> Dict[str, Any]:
    return {"content": [_text_block(json.dumps(payload, ensure_ascii=False))]}


def _err_result(message: str) -> Dict[str, Any]:
    return {"content": [_text_block(message)], "isError": True}


# ── tool implementations ──

def _tool_search(arguments: Dict[str, Any]) -> Dict[str, Any]:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        return _err_result("'query' is required")
    channels = arguments.get("channels")
    limit = int(arguments.get("limit", 5))
    all_channels = bool(arguments.get("all", False))
    result = search_unified(
        query,
        channels=channels if isinstance(channels, str) else None,
        limit=limit,
        default_only=not all_channels,
    )
    return _ok_result(result)


def _dispatch_read(target: str, timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    readers = [ch for ch in get_all_channels() if find_action(ch, "read")]
    channel = next((ch for ch in readers if ch.can_handle(target)), None)
    if channel is None:
        return {"ok": False, "error": {"code": BAD_INPUT, "message": "no channel can read this URL"}}
    return run_action(channel, "read", {"target": target}, timeout=timeout)


def _tool_read(arguments: Dict[str, Any]) -> Dict[str, Any]:
    target = arguments.get("target")
    if not isinstance(target, str) or not target.strip():
        return _err_result("'target' (a URL) is required")
    return _ok_result(_dispatch_read(target))


def _tool_diff(arguments: Dict[str, Any]) -> Dict[str, Any]:
    before = arguments.get("before")
    after = arguments.get("after")
    if not isinstance(before, str) or not isinstance(after, str):
        return _err_result("'before' and 'after' (snapshot file paths) are required")
    key = arguments.get("key", "url")
    if key not in ("url", "title"):
        return _err_result("'key' must be 'url' or 'title'")
    try:
        return _ok_result(compare_snapshots(before, after, key=key))
    except SnapshotError as exc:
        return _err_result(f"diff failed: {exc}")


def _tool_list_channels(_arguments: Dict[str, Any]) -> Dict[str, Any]:
    channels = [
        {
            "name": ch.name,
            "description": ch.description,
            "level": ch.level,
            "actions": [{"name": a.name, "help": a.help} for a in ch.actions],
        }
        for ch in get_all_channels()
    ]
    return _ok_result({"channels": channels})


def _tool_list_saved(_arguments: Dict[str, Any]) -> Dict[str, Any]:
    from agent_reach.watch_store import list_watches

    return _ok_result({"watches": list_watches()})


def _tool_run_saved(arguments: Dict[str, Any]) -> Dict[str, Any]:
    from agent_reach.watch_store import get_watch, record_run
    from agent_reach.channels import get_channel as resolve_channel

    watch_id = arguments.get("id")
    if not isinstance(watch_id, str) or not watch_id.strip():
        return _err_result("'id' is required")
    watch = get_watch(watch_id)
    if watch is None:
        return _err_result(f"saved search '{watch_id}' not found")
    channel = resolve_channel(watch["channel"])
    if channel is None:
        return _err_result(f"saved channel '{watch['channel']}' is unavailable")
    result = run_action(channel, watch["action"], watch["params"], timeout=DEFAULT_TIMEOUT)
    saved = record_run(watch_id, result)
    return _ok_result({"watch": saved, "result": result})


TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search",
        "description": "Cross-channel search: run one query across many channels and return one "
                       "source-tagged, diffable snapshot. Use --all equivalent via 'all:true' to "
                       "include optional/experimental channels.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "search terms"},
                "channels": {"type": "string", "description": "comma-separated channel names to restrict to"},
                "limit": {"type": "integer", "description": "max results per channel", "default": 5},
                "all": {"type": "boolean", "description": "include optional/experimental channels", "default": False},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read",
        "description": "Read a public URL through the channel that can handle it (GitHub repo/issue, "
                       "YouTube video, web page, Threads post, …) and return normalized item(s).",
        "inputSchema": {
            "type": "object",
            "properties": {"target": {"type": "string", "description": "the URL to read"}},
            "required": ["target"],
        },
    },
    {
        "name": "diff",
        "description": "Compare two saved JSON snapshots offline and report added/removed/changed/unchanged.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "string", "description": "path to the earlier snapshot JSON"},
                "after": {"type": "string", "description": "path to the later snapshot JSON"},
                "key": {"type": "string", "enum": ["url", "title"], "default": "url"},
            },
            "required": ["before", "after"],
        },
    },
    {
        "name": "list_channels",
        "description": "List every available channel, its level, and the actions it exposes.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_saved",
        "description": "List saved searches stored on this device.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "run_saved",
        "description": "Re-run a saved search by id and record the result as a new snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "saved search id"}},
            "required": ["id"],
        },
    },
]

_HANDLERS: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
    "search": _tool_search,
    "read": _tool_read,
    "diff": _tool_diff,
    "list_channels": _tool_list_channels,
    "list_saved": _tool_list_saved,
    "run_saved": _tool_run_saved,
}


def handle_message(obj: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC request; return a response object (or None for notifications)."""
    method = obj.get("method")
    msg_id = obj.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": obj.get("params", {}).get("protocolVersion", SUPPORTED_PROTOCOL),
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "notifications/initialized" or method == "notifications/cancelled":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": TOOLS},
        }
    if method == "tools/call":
        params = obj.get("params", {})
        name = params.get("name")
        handler = _HANDLERS.get(name)
        if handler is None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"unknown tool: {name}"},
            }
        try:
            result = handler(params.get("arguments", {}) or {})
        except Exception as exc:  # noqa: BLE001 - surface as a tool error, never crash the server
            result = _err_result(f"{type(exc).__name__}: {exc}")
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}
    # Unknown method: answer notifications with nothing, requests with a method error.
    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def serve(in_stream=sys.stdin, out_stream=sys.stdout) -> None:
    """Read newline-delimited JSON-RPC frames from stdin, write responses to stdout."""
    for line in in_stream:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        response = handle_message(obj)
        if response is not None:
            out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
            out_stream.flush()

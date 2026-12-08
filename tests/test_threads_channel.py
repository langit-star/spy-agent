"""Tests for the experimental Threads channel (HTTP mocked — no live network)."""

import json
from types import SimpleNamespace
from unittest import mock

import agent_reach.channels.threads as threads_mod
from agent_reach.channels.threads import ThreadsChannel, _posts_from_payload
from agent_reach.runtime.result import PLATFORM_BLOCKED, RATE_LIMITED, UPSTREAM_BROKEN


def _graphql_bytes(edges):
    payload = {
        "data": {
            "xdt_api__v1__text_feed_with_context_recent_search": {"edges": edges}
        }
    }
    return json.dumps(payload).encode("utf-8")


def _html_with_data(post_dict):
    blob = json.dumps({"__marker__": {"thread_items": [{"post": post_dict}]}})
    return f"<html><script>window.__THREADS_DATA__ = {blob};</script></html>".encode("utf-8")


POST = {
    "id": "p1",
    "permalink": "https://www.threads.net/@alice/post/1",
    "caption": "AI agents are cool",
    "taken_at": 1700000000,
    "like_count": 12,
    "view_count": 300,
    "user": {"username": "alice", "full_name": "Alice"},
}


def test_can_handle():
    ch = ThreadsChannel()
    assert ch.can_handle("https://www.threads.net/@alice")
    assert ch.can_handle("https://threads.net/t/abc/def")
    assert not ch.can_handle("https://github.com/x")
    assert [a.name for a in ch.actions] == ["search", "read"]


def test_posts_from_payload_recursive():
    edges = [{"node": {"thread_items": [{"post": POST}]}}]
    payload = json.loads(_graphql_bytes(edges).decode("utf-8"))
    items = _posts_from_payload(payload)
    assert len(items) == 1
    it = items[0]
    assert it["url"] == POST["permalink"]
    assert it["author"] == "alice"
    assert it["published_at"] == "2023-11-14T22:13:20Z"
    assert it["text"] == "AI agents are cool"
    assert it["raw"]["like_count"] == 12


def test_search_happy_path(monkeypatch):
    ch = ThreadsChannel()
    edges = [{"node": {"thread_items": [{"post": POST}]}}]

    def fake_http(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        if "/api/graphql" in url:
            return _graphql_bytes(edges)
        # the initial /search page load (for lsd/cookie)
        return b"<html></html>"

    monkeypatch.setattr(threads_mod, "http_request", fake_http)
    items = ch._search(query="ai agent", limit=5, timeout=10)
    assert len(items) == 1
    assert items[0]["url"] == POST["permalink"]


def test_search_falls_back_to_html_blob(monkeypatch):
    ch = ThreadsChannel()

    def fake_http(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        if "/api/graphql" in url:
            # GraphQL returns something unparseable → fall back to HTML blob
            return b"not json"
        return _html_with_data(POST)

    monkeypatch.setattr(threads_mod, "http_request", fake_http)
    items = ch._search(query="ai agent", limit=5, timeout=10)
    assert len(items) == 1
    assert items[0]["url"] == POST["permalink"]


def test_search_empty_raises_upstream_broken(monkeypatch):
    ch = ThreadsChannel()

    def fake_http(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        if "/api/graphql" in url:
            return b"{}"
        return b"<html></html>"

    monkeypatch.setattr(threads_mod, "http_request", fake_http)
    try:
        ch._search(query="x", limit=5, timeout=10)
        assert False, "expected ReachError"
    except Exception as exc:  # noqa: BLE001
        assert exc.code == UPSTREAM_BROKEN


def test_blocked_and_rate_limited_mapping(monkeypatch):
    ch = ThreadsChannel()

    def blocked(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        raise threads_mod.ReachError(PLATFORM_BLOCKED, "403 blocked")

    def limited(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        raise threads_mod.ReachError(RATE_LIMITED, "429 too many")

    monkeypatch.setattr(threads_mod, "http_request", blocked)
    try:
        ch._search(query="x", limit=5, timeout=10)
    except Exception as exc:  # noqa: BLE001
        assert exc.code == PLATFORM_BLOCKED

    monkeypatch.setattr(threads_mod, "http_request", limited)
    try:
        ch._search(query="x", limit=5, timeout=10)
    except Exception as exc:  # noqa: BLE001
        assert exc.code == RATE_LIMITED


def test_read_from_html_blob(monkeypatch):
    ch = ThreadsChannel()
    monkeypatch.setattr(threads_mod, "http_request", lambda *a, **k: _html_with_data(POST))
    items = ch._read(target="https://www.threads.net/@alice/post/1", timeout=10)
    assert len(items) == 1
    assert items[0]["url"] == POST["permalink"]


def test_integration_with_unified_search(monkeypatch):
    import agent_reach.unified_search as us

    monkeypatch.setattr(us, "get_all_channels", lambda: [ThreadsChannel()])
    edges = [{"node": {"thread_items": [{"post": POST}]}}]

    def fake_http(url, *, timeout=30.0, data=None, headers=None, max_bytes=None):
        if "/api/graphql" in url:
            return _graphql_bytes(edges)
        return b"<html></html>"

    monkeypatch.setattr(threads_mod, "http_request", fake_http)
    # threads is experimental → excluded by default; use default_only=False
    out = us.search_unified("ai agent", default_only=False)
    sources = {s["channel"]: s for s in out["sources"]}
    assert sources["threads"]["ok"] is True
    assert out["items"][0]["source"] == "threads"
    assert out["items"][0]["url"] == POST["permalink"]


def test_default_search_excludes_experimental(monkeypatch):
    import agent_reach.unified_search as us

    # only the experimental threads channel exists
    monkeypatch.setattr(us, "get_all_channels", lambda: [ThreadsChannel()])
    out = us.search_unified("ai agent")  # default_only=True
    assert out["sources"] == []  # excluded by default
    assert out["items"] == []

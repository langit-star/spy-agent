"""Tests for the cross-channel unified search command."""

from types import SimpleNamespace
from unittest import mock

import agent_reach.unified_search as us


def _channel(name, level="default", has_limit=True):
    action = SimpleNamespace(
        name="search",
        params=[SimpleNamespace(name="limit")] if has_limit else [],
    )
    return SimpleNamespace(name=name, level=level, actions=[action])


def _ok(channel_name, items):
    return {"ok": True, "channel": channel_name, "action": "search",
            "items": items, "meta": {"attempts": []}, "error": None}


def _err(channel_name, code="NEED_SETUP", message="not installed"):
    return {"ok": False, "channel": channel_name, "action": "search",
            "items": [], "meta": {"attempts": []},
            "error": {"code": code, "message": message}}


def _router(responses):
    def run_action(channel, action_name, params, *, timeout=30.0, only_backend=None):
        assert action_name == "search"
        return responses[channel.name]
    return run_action


def test_merges_default_level_channels_and_tags_source():
    channels = [_channel("github"), _channel("youtube"), _channel("reddit", "optional")]
    responses = {
        "github": _ok("github", [{"title": "A", "url": "https://github.com/a"}]),
        "youtube": _ok("youtube", [{"title": "B", "url": "https://youtube.com/b"}]),
        "reddit": _ok("reddit", [{"title": "C", "url": "https://reddit.com/c"}]),
    }
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", _router(responses)):
        out = us.search_unified("python")

    assert out["ok"] is True
    assert out["command"] == "search"
    assert out["query"] == "python"
    # reddit is optional → excluded by default_only
    assert [s["channel"] for s in out["sources"]] == ["github", "youtube"]
    assert [i["source"] for i in out["items"]] == ["github", "youtube"]
    assert out["meta"]["total"] == 2


def test_dedup_by_canonical_url_across_channels():
    channels = [_channel("github"), _channel("youtube")]
    responses = {
        "github": _ok("github", [{"title": "A", "url": "https://example.com/x"}]),
        "youtube": _ok("youtube", [{"title": "A2", "url": "https://example.com/x?utm_source=yt"}]),
    }
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", _router(responses)):
        out = us.search_unified("same link")

    # The two URLs are the same after canonicalization → one item kept.
    assert out["meta"]["total"] == 1
    assert out["items"][0]["source"] == "github"


def test_channels_filter_restricts_to_named():
    channels = [_channel("github"), _channel("youtube")]
    responses = {
        "github": _ok("github", [{"title": "A", "url": "https://github.com/a"}]),
        "youtube": _ok("youtube", [{"title": "B", "url": "https://youtube.com/b"}]),
    }
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", _router(responses)):
        out = us.search_unified("q", channels="github")

    assert [s["channel"] for s in out["sources"]] == ["github"]
    assert out["meta"]["total"] == 1


def test_all_flag_includes_optional_channels():
    channels = [_channel("github"), _channel("reddit", "optional")]
    responses = {
        "github": _ok("github", [{"title": "A", "url": "https://github.com/a"}]),
        "reddit": _ok("reddit", [{"title": "C", "url": "https://reddit.com/c"}]),
    }
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", _router(responses)):
        out = us.search_unified("q", default_only=False)

    assert {s["channel"] for s in out["sources"]} == {"github", "reddit"}
    assert out["meta"]["total"] == 2


def test_failed_channel_reported_and_skipped():
    channels = [_channel("github"), _channel("twitter", "experimental")]
    responses = {
        "github": _ok("github", [{"title": "A", "url": "https://github.com/a"}]),
        "twitter": _err("twitter", "NEED_LOGIN", "login required"),
    }
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", _router(responses)):
        out = us.search_unified("q", default_only=False, include_errors=True)

    failed = next(s for s in out["sources"] if s["channel"] == "twitter")
    assert failed["ok"] is False
    assert failed["code"] == "NEED_LOGIN"
    assert out["errors"][0]["channel"] == "twitter"
    # successful items are still returned
    assert out["meta"]["total"] == 1


def test_passes_limit_only_when_action_accepts_it():
    seen = {}

    def run_action(channel, action_name, params, *, timeout=30.0, only_backend=None):
        seen[channel.name] = params
        return _ok(channel.name, [])

    channels = [_channel("github", has_limit=True), _channel("web", has_limit=False)]
    with mock.patch.object(us, "get_all_channels", return_value=channels), \
         mock.patch.object(us, "run_action", run_action):
        us.search_unified("q", limit=7)

    assert seen["github"].get("limit") == 7
    assert "limit" not in seen["web"]

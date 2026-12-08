import json

import pytest

from agent_reach import watch_store


def test_save_list_and_delete_watch(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    saved = watch_store.save_watch("  My search  ", "web", "search", {"query": "spy agent", "limit": 3})
    assert saved["name"] == "My search"
    assert saved["params"] == {"query": "spy agent", "limit": 3}
    assert len(watch_store.list_watches()) == 1
    assert watch_store.delete_watch(saved["id"])
    assert watch_store.list_watches() == []


def test_watch_name_and_channel_validation(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    with pytest.raises(watch_store.WatchError):
        watch_store.save_watch("", "web", "search", {"query": "x"})
    with pytest.raises(watch_store.WatchError):
        watch_store.save_watch("valid", "../evil", "search", {})


def test_record_run_captures_result_and_changes(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    saved = watch_store.save_watch("Search", "web", "search", {"query": "cats"})
    first = {"ok": True, "items": [{"url": "https://example.com/a", "title": "A"}], "meta": {}}
    second = {"ok": True, "items": [
        {"url": "https://example.com/a", "title": "A revised"},
        {"url": "https://example.com/b", "title": "B"},
    ], "meta": {}}
    one = watch_store.record_run(saved["id"], first)
    two = watch_store.record_run(saved["id"], second)
    assert len(one["snapshots"]) == 1
    assert two["result_count"] == 2
    assert two["change_count"] == 2
    assert {c["kind"] for c in two["latest"]["changes"]} == {"added", "changed"}
    loaded = json.loads((tmp_path / f"{saved['id']}.json").read_text())
    assert len(loaded["snapshots"]) == 2


def test_monitor_interval_is_bounded(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    saved = watch_store.save_watch("Search", "web", "search", {"query": "cats"})
    with pytest.raises(watch_store.WatchError):
        watch_store.configure_schedule(saved["id"], 10)
    enabled = watch_store.configure_schedule(saved["id"], 3600)
    assert enabled["monitor_enabled"]
    assert enabled["monitor_interval_seconds"] == 3600
    disabled = watch_store.configure_schedule(saved["id"], None)
    assert not disabled["monitor_enabled"]


def test_invalid_id_rejected():
    with pytest.raises(watch_store.WatchError):
        watch_store.get_watch("../../state")


def test_record_run_does_not_alert_on_unstable_identity(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    saved = watch_store.save_watch("Unstable", "web", "search", {"query": "x"})
    watch_store.record_run(saved["id"], {"ok": True, "items": [{"author": "one"}]})
    result = watch_store.record_run(saved["id"], {"ok": True, "items": [{"author": "two"}]})
    assert result["latest"]["changes"] == [{"kind": "uncomparable", "message": "items do not all have a stable title"}]
    assert result["change_count"] == 0


def test_search_snapshot_size_is_capped(monkeypatch, tmp_path):
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    saved = watch_store.save_watch("Bounded", "web", "search", {"query": "x"})
    result = watch_store.record_run(saved["id"], {"ok": True, "items": [
        {"url": f"https://example.org/{i}", "title": f"Result {i}", "text": "x" * 2000}
        for i in range(watch_store.MAX_RESULT_ITEMS + 5)
    ]})
    assert result["result_count"] == watch_store.MAX_RESULT_ITEMS
    assert len(result["latest"]["items"][0]["text"]) == watch_store.MAX_TEXT_CHARS

import json

import pytest

from agent_reach.snapshot_diff import SnapshotError, compare_snapshots


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_diff_reports_added_removed_changed_and_unchanged(tmp_path):
    before = write(tmp_path / "before.json", {"items": [
        {"url": "https://a", "title": "old"},
        {"url": "https://b", "title": "same"},
        {"url": "https://c", "title": "gone"},
    ]})
    after = write(tmp_path / "after.json", {"items": [
        {"url": "https://a", "title": "new"},
        {"url": "https://b", "title": "same"},
        {"url": "https://d", "title": "new item"},
    ]})

    result = compare_snapshots(before, after)

    assert result["summary"] == {
        "before": 3, "after": 3, "added": 1, "removed": 1, "changed": 1, "unchanged": 1
    }
    assert result["added"] == [{"url": "https://d"}]
    assert result["removed"] == [{"url": "https://c"}]
    assert result["changed"] == [{"url": "https://a", "fields": ["title"]}]


def test_supports_plain_arrays_and_title_identity(tmp_path):
    before = write(tmp_path / "old.json", [{"title": "old"}])
    after = write(tmp_path / "new.json", [{"title": "new"}])
    result = compare_snapshots(before, after, key="title")
    assert result["added"] == [{"title": "new"}]
    assert result["removed"] == [{"title": "old"}]


@pytest.mark.parametrize("key", ["raw", "author", ""])
def test_rejects_unsupported_identity_key(tmp_path, key):
    before = write(tmp_path / "old.json", [])
    with pytest.raises(SnapshotError, match="key must"):
        compare_snapshots(before, before, key=key)


def test_rejects_duplicate_identity(tmp_path):
    before = write(tmp_path / "old.json", [{"url": "x"}, {"url": "x"}])
    after = write(tmp_path / "new.json", [])
    with pytest.raises(SnapshotError, match="duplicate"):
        compare_snapshots(before, after)


def test_rejects_bad_item_shape(tmp_path):
    before = write(tmp_path / "old.json", {"items": "not an array"})
    after = write(tmp_path / "new.json", [])
    with pytest.raises(SnapshotError, match="items array"):
        compare_snapshots(before, after)


def test_cli_diff_emits_json(monkeypatch, capsys, tmp_path):
    from agent_reach.runtime import cli

    before = write(tmp_path / "before.json", [{"url": "same"}])
    after = write(tmp_path / "after.json", [{"url": "same", "title": "changed"}])
    monkeypatch.setattr(cli, "_SHOW_NOTICE", False)
    assert cli.main(["diff", str(before), str(after)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["command"] == "diff"
    assert result["summary"]["changed"] == 1


def test_cli_diff_invalid_input_returns_json_error(monkeypatch, capsys, tmp_path):
    from agent_reach.runtime import cli

    missing = tmp_path / "missing.json"
    monkeypatch.setattr(cli, "_SHOW_NOTICE", False)
    assert cli.main(["diff", str(missing), str(missing)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert "cannot read JSON snapshot" in result["error"]

import json

from agent_reach.runtime import cli


def test_save_and_saved_commands(monkeypatch, capsys, tmp_path):
    from agent_reach import watch_store
    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    assert cli.main(["save", "My web", "web", "search", "--query", "cats", "--limit", "3"]) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["ok"]
    watch_id = saved["watch"]["id"]
    assert cli.main(["saved"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["watches"][0]["id"] == watch_id
    assert listing["watches"][0]["params"] == {"query": "cats", "limit": 3}


def test_watch_rejects_invalid_channel(capsys):
    assert cli.main(["save", "Bad", "nope", "search", "--query", "cats"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["ok"]
    assert "unknown channel" in result["error"]

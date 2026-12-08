import http.client
import json
import threading

import pytest

from agent_reach.runtime.result import envelope
from agent_reach.watch_server import _Server, make_handler, serve


def test_api_requires_session_token_and_host():
    token = "test-token-123"
    server = _Server(("127.0.0.1", 0), make_handler("127.0.0.1", token))
    actual = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", actual, timeout=2)
        conn.request("GET", "/api/watches", headers={"Host": f"127.0.0.1:{actual}"})
        response = conn.getresponse()
        assert response.status == 403
        response.read()
        conn.request("GET", "/api/watches", headers={
            "Host": f"127.0.0.1:{actual}", "X-Spy-Agent-Token": token,
        })
        response = conn.getresponse()
        assert response.status == 200
        assert json.loads(response.read()) == {"watches": []}
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_api_serves_authenticated_dashboard_assets():
    token = "asset-token"
    server = _Server(("127.0.0.1", 0), make_handler("127.0.0.1", token))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        conn.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
        response = conn.getresponse()
        html = response.read().decode()
        assert response.status == 200
        assert 'name="spy-agent-token" content="asset-token"' in html
        assert 'id="create-form"' in html
        assert '/assets/watch_ui.js' in html
        conn.request("GET", "/assets/watch_ui.js", headers={"Host": f"127.0.0.1:{port}"})
        response = conn.getresponse()
        assert response.status == 200
        assert b"api('/channels')" in response.read()
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_api_can_run_and_record_search(monkeypatch, tmp_path):
    from agent_reach import watch_store
    from agent_reach.channels.base import Action, Channel, Param

    class FakeChannel(Channel):
        name = "sample"
        description = "test channel"
        actions = (Action(name="search", help="find items", params=(Param(name="query", help="query", type=str, required=True),), backends=(("fake", "fake_search"),)),)
        def can_handle(self, url):
            return False

    monkeypatch.setattr(watch_store, "_root", lambda: tmp_path)
    monkeypatch.setattr("agent_reach.watch_server.unified_channels", lambda: [FakeChannel()])
    monkeypatch.setattr("agent_reach.watch_server.validate_watch", lambda channel, action, params: params)
    monkeypatch.setattr("agent_reach.watch_server.run_action", lambda *args, **kwargs: envelope(
        channel="sample", action="search", backend="fixture",
        items=[{"url": "https://example.org/item", "title": "Fixture result"}],
    ))
    token = "run-token"
    server = _Server(("127.0.0.1", 0), make_handler("127.0.0.1", token))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    headers = {"Host": f"127.0.0.1:{port}", "X-Spy-Agent-Token": token, "Content-Type": "application/json"}
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        conn.request("POST", "/api/watches", body=json.dumps({"name": "test", "channel": "sample", "action": "search", "params": {"query": "demo"}}), headers=headers)
        response = conn.getresponse()
        created = json.loads(response.read())
        assert response.status == 201
        watch_id = created["id"]
        conn.request("POST", f"/api/watches/{watch_id}/run", body="{}", headers=headers)
        response = conn.getresponse()
        ran = json.loads(response.read())
        assert response.status == 200
        assert ran["watch"]["result_count"] == 1
        assert ran["watch"]["latest"]["items"][0]["title"] == "Fixture result"
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_ui_binds_loopback_only():
    with pytest.raises(ValueError, match="loopback"):
        serve("0.0.0.0", 0, open_browser=False)

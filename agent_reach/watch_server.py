"""Loopback-only dashboard that runs saved searches through Agent Reach."""
from __future__ import annotations

import argparse
import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from agent_reach.runtime.cli import unified_channels
from agent_reach.runtime.dispatch import DEFAULT_TIMEOUT, run_action
from agent_reach.watch_store import (
    WatchError,
    configure_schedule,
    delete_watch,
    get_watch,
    list_watches,
    record_run,
    save_watch,
    validate_watch,
)

MAX_BODY = 16 * 1024


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def make_handler(expected_host: str, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SpyAgentLocal/1"

        def log_message(self, fmt, *args):
            return

        def _reply(self, status: int, payload, content_type="application/json; charset=utf-8"):
            if content_type.startswith("application/json"):
                body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            else:
                body = payload if isinstance(payload, bytes) else str(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            # Host/origin and a per-process secret prevent DNS rebinding, CSRF,
            # and drive-by access from another local website.
            host = self.headers.get("Host", "").lower()
            port = self.server.server_address[1]
            allowed = {f"{expected_host}:{port}".lower(),
                       f"127.0.0.1:{port}", f"localhost:{port}"}
            if host not in allowed:
                return False
            supplied = self.headers.get("X-Spy-Agent-Token", "")
            if not secrets.compare_digest(supplied, token):
                return False
            origin = self.headers.get("Origin", "")
            if origin and origin not in {f"http://{value}" for value in allowed}:
                return False
            fetch_site = self.headers.get("Sec-Fetch-Site", "")
            return fetch_site in ("", "same-origin", "none")

        def _json(self):
            raw_len = self.headers.get("Content-Length", "0")
            if not raw_len.isdigit() or int(raw_len) > MAX_BODY:
                raise WatchError("request body too large")
            raw = self.rfile.read(int(raw_len))
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise WatchError("invalid JSON body") from exc
            if not isinstance(value, dict):
                raise WatchError("JSON body must be an object")
            return value

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                html = Path(__file__).resolve().parent.parent / "index.html"
                try:
                    content = html.read_text(encoding="utf-8")
                    dashboard = Path(__file__).with_name("watch_dashboard.html").read_text(encoding="utf-8")
                    # Public root is a marketing shell with a demo-only section.
                    # Keep the live dashboard additive and in-place on localhost.
                    marker = '    <section class="shell section reveal" id="workflow">'
                    if marker not in content:
                        raise OSError("UI insertion point is missing")
                    content = content.replace(marker, dashboard + marker, 1)
                    content = content.replace("docs/assets/spy-agent-mark.svg", "/assets/mark.svg")
                    content = content.replace("<meta name=\"theme-color\" content=\"#09120f\">",
                                              f'<meta name="theme-color" content="#09120f"><meta name="spy-agent-token" content="{token}">')
                    content = content.replace("  <script>\n    (()=>{", '  <script src="/assets/watch_ui.js" defer></script>\n  <script>\n    (()=>{')
                    self._reply(200, content.encode("utf-8"), "text/html; charset=utf-8")
                except OSError:
                    self._reply(404, {"error": "UI file not found"})
                return
            if self.path in ("/assets/watch_ui.js", "/assets/mark.svg"):
                if self.path.endswith(".js"):
                    asset = Path(__file__).with_name("watch_ui.js")
                    typ = "text/javascript; charset=utf-8"
                else:
                    asset = Path(__file__).resolve().parent.parent / "docs" / "assets" / "spy-agent-mark.svg"
                    typ = "image/svg+xml"
                try:
                    self._reply(200, asset.read_bytes(), typ)
                except OSError:
                    self._reply(404, {"error": "asset not found"})
                return
            if self.path == "/api/channels":
                if not self._authorized():
                    self._reply(403, {"error": "local UI session token required"})
                    return
                self._reply(200, [{"name": ch.name, "description": ch.description,
                                  "actions": [{"name": a.name, "help": a.help,
                                               "params": [{"name": p.name, "help": p.help,
                                                          "required": p.required, "type": p.type.__name__,
                                                          "default": p.default}
                                                         for p in a.params]}
                                              for a in ch.actions]} for ch in unified_channels()])
                return
            if not self._authorized():
                self._reply(403, {"error": "same-origin local UI request required"})
                return
            if self.path == "/api/watches":
                try:
                    self._reply(200, {"watches": list_watches()})
                except WatchError as exc:
                    self._reply(400, {"error": str(exc)})
                return
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/watches/"):
                watch_id = unquote(parsed.path.rsplit("/", 1)[-1])
                try:
                    self._reply(200, get_watch(watch_id))
                except WatchError as exc:
                    self._reply(404, {"error": str(exc)})
                return
            self._reply(404, {"error": "not found"})

        def do_POST(self):
            if not self._authorized():
                self._reply(403, {"error": "same-origin local UI request required"})
                return
            try:
                data = self._json()
                if self.path == "/api/watches":
                    channel = str(data.get("channel", ""))
                    action = str(data.get("action", ""))
                    params = data.get("params", {})
                    if not isinstance(params, dict):
                        raise WatchError("params must be an object")
                    params = validate_watch(channel, action, params)
                    name = data.get("name", "")
                    result = save_watch(name, channel, action, params)
                    self._reply(201, result)
                    return
                if self.path.startswith("/api/watches/") and self.path.endswith("/schedule"):
                    watch_id = unquote(self.path[len("/api/watches/"):-len("/schedule")].strip("/"))
                    interval = data.get("interval_seconds")
                    if interval is not None and (isinstance(interval, bool) or not isinstance(interval, int)):
                        raise WatchError("interval_seconds must be an integer or null")
                    self._reply(200, configure_schedule(watch_id, interval))
                    return
                if self.path.startswith("/api/watches/") and self.path.endswith("/run"):
                    watch_id = unquote(self.path[len("/api/watches/"):-len("/run")].strip("/"))
                    watch = get_watch(watch_id)
                    channel = next((ch for ch in unified_channels() if ch.name == watch["channel"]), None)
                    if channel is None:
                        raise WatchError("saved channel is no longer available")
                    result = run_action(channel, watch["action"], watch["params"], timeout=DEFAULT_TIMEOUT)
                    saved = record_run(watch_id, result)
                    self._reply(200, {"ok": bool(result.get("ok")), "watch": saved,
                                      "result": result, "new_changes": (saved.get("latest") or {}).get("changes", [])})
                    return
                self._reply(404, {"error": "not found"})
            except WatchError as exc:
                self._reply(400, {"error": str(exc)})
            except Exception as exc:  # malformed JSON, filesystem and channel validation failures
                self._reply(400, {"error": str(exc)[:300]})

        def do_DELETE(self):
            if not self._authorized():
                self._reply(403, {"error": "same-origin local UI request required"})
                return
            prefix = "/api/watches/"
            if not self.path.startswith(prefix):
                self._reply(404, {"error": "not found"})
                return
            watch_id = unquote(self.path[len(prefix):])
            try:
                delete_watch(watch_id)
                self._reply(200, {"ok": True, "deleted": watch_id})
            except WatchError as exc:
                self._reply(404, {"error": str(exc)})

    return Handler


def _monitor_loop(stop: threading.Event):
    """Run only explicitly enabled saved searches on their chosen cadence."""
    while not stop.wait(20):
        try:
            now = __import__("time").time()
            for row in list_watches():
                if not row.get("monitor_enabled") or not row.get("next_run"):
                    continue
                if float(row["next_run"]) > now:
                    continue
                try:
                    watch = get_watch(row["id"])
                    channel = next((ch for ch in unified_channels() if ch.name == watch["channel"]), None)
                    if channel is None:
                        configure_schedule(row["id"], None)
                        continue
                    result = run_action(channel, watch["action"], watch["params"], timeout=DEFAULT_TIMEOUT)
                    saved = record_run(row["id"], result)
                    interval = saved.get("monitor_interval_seconds")
                    if interval:
                        configure_schedule(row["id"], int(interval))
                except (WatchError, OSError, ValueError):
                    continue
        except (WatchError, OSError, ValueError):
            continue


def serve(host: str = "127.0.0.1", port: int = 8765, *, open_browser: bool = True) -> int:
    import ipaddress
    try:
        parsed = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ValueError("host must be a loopback IP address") from exc
    if not parsed.is_loopback or parsed.version != 4:
        raise ValueError("Spy Agent UI binds to IPv4 loopback only; remote binds are blocked")
    if not 0 <= port <= 65535:
        raise ValueError("port must be between 0 and 65535")
    token = secrets.token_urlsafe(32)
    server = _Server((str(parsed), port), make_handler(str(parsed), token))
    actual_port = server.server_address[1]
    display_host = "127.0.0.1" if parsed.version == 4 else "[::1]"
    url = f"http://{display_host}:{actual_port}/"
    print(json.dumps({"ok": True, "url": url, "host": host, "port": actual_port,
                      "notice": "Local-only UI; search results stay on this device."}, ensure_ascii=False), flush=True)
    if open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    stop = threading.Event()
    monitor = threading.Thread(target=_monitor_loop, args=(stop,), name="spy-agent-monitor", daemon=True)
    monitor.start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
    return 0


def main(args=None):
    parser = argparse.ArgumentParser(prog="spy-agent ui")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    ns = parser.parse_args(args)
    try:
        return serve(ns.host, ns.port, open_browser=not ns.no_browser)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
        return 1

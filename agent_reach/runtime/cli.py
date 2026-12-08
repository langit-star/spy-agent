# -*- coding: utf-8 -*-
"""Unified entry for Agent Reach.

Agent commands:      <channel> <action>, read <url>, channels
Management commands: setup, add, remove, update, doctor, uninstall, configure, version
                     snapshot diff

Everything prints one JSON object to stdout so agents never parse prose; logs
go to stderr. Exit code 0 = ok, 1 = error. Exceptions for humans: `help`, and
`--text` on setup / doctor / check. `login` shows the upstream's interactive
output (QR codes, prompts) on stderr so stdout still carries only the JSON.

When a newer release is known (cached by an explicit update --check), every JSON object carries meta.update = {current, latest, notes}.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, cast

from agent_reach.channels import get_all_channels
from agent_reach.channels.base import Action, Channel
from agent_reach.utils.process import utf8_subprocess_env

from . import browser
from .dispatch import DEFAULT_TIMEOUT, find_action, run_action
from .result import (
    BAD_INPUT,
    DEFAULT_HINTS,
    NEED_SETUP,
    SCHEMA_VERSION,
    UPSTREAM_BROKEN,
    ReachError,
    envelope,
)
from .sessions import clear_session, has_login_state, import_legacy_state, session_env

_MANAGEMENT = (
    "setup", "add", "remove", "update", "doctor", "uninstall", "configure", "version",
)

#: Budget for rebuilding a session after a native login exited 0 with no credential.
_RECOVER_TIMEOUT = 30.0

HELP = """agent-reach — internet access for AI agents (all output is JSON)

For agents:
  agent-reach channels                    list channels, actions, params
  agent-reach <channel> <action> [args]   e.g. agent-reach bilibili search python
  agent-reach read <url>                  read a link with the matching channel
  agent-reach diff <before.json> <after.json>  compare saved result snapshots
  Search/read try declared public web routes first; --backend selects a site tool
  --backend public-web                  public web route only; no browser fallback

For the user:
  agent-reach setup [--text]              install defaults and skill; --text displays the capability tables
  agent-reach add <channel>               install channel dependencies and prepare its browser
  agent-reach remove <channel>            remove a channel (defaults too) and what only it used
  agent-reach login|logout <channel>      log in (the user does it) / forget the login
  agent-reach browser setup|status|stop   headless shared browser; login opens a window
  agent-reach browser profiles|use ID    choose an existing local login source
  agent-reach skill [link|unlink <dir>]   where the agent skill is; link it for another AI, or unlink one for good
  agent-reach doctor [--text]             status of every channel and installed tool versions (no network)
  agent-reach check [channel] [--text]    live-test channels; --search tests search/jobs only
  agent-reach update [--check]            upgrade Agent Reach, every added channel's tools and the skill
  agent-reach configure <key> [value]     groq-key | openai-key | proxy | github-token | browser-port
  agent-reach uninstall [--dry-run]       remove everything Agent Reach installed
"""


def unified_channels() -> List[Channel]:
    """Channels exposed on the command line."""
    return get_all_channels()


def _channel(name: str) -> Optional[Channel]:
    return next((ch for ch in unified_channels() if ch.name == name), None)


def _mgmt(action: str, fn, *args, **kwargs) -> int:
    """Run a management function and print {schema_version, ok, action, result, error}."""
    try:
        result, error = fn(*args, **kwargs), None
    except ReachError as err:
        result = None
        error = {"code": err.code, "message": err.message, "hint": err.hint or DEFAULT_HINTS.get(err.code, "")}
    return _emit({"schema_version": SCHEMA_VERSION, "ok": error is None, "action": action,
                  "result": result, "error": error})


class _ArgError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    """argparse that raises instead of printing usage and exiting."""

    def error(self, message: str):
        raise _ArgError(message)


#: Attach meta.update to JSON output (off for `update`, which reports versions itself).
_SHOW_NOTICE = True


def _emit(payload: dict) -> int:
    if _SHOW_NOTICE:
        from .update_notice import notice

        info = notice()
        if info:
            meta = payload.get("meta")
            payload["meta"] = {**(meta if isinstance(meta, dict) else {}), "update": info}
    output = json.dumps(payload, ensure_ascii=False)
    try:
        output.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        output = json.dumps(payload, ensure_ascii=True)
    sys.stdout.write(output + "\n")
    sys.stdout.flush()
    return 0 if payload.get("ok") else 1


def _usage(channel: Channel, action: Action) -> str:
    parts = ["agent-reach", channel.name, action.name]
    for p in action.params:
        parts.append(f"<{p.name}>" if p.required else f"[--{p.name} {p.name.upper()}]")
    return " ".join(parts)


def _bad_input(channel: Optional[str], action: Optional[str], message: str) -> int:
    return _emit(envelope(channel=channel, action=action, error=ReachError(BAD_INPUT, message)))


def _parse_action_args(action: Action, args: Sequence[str]) -> Dict[str, object]:
    parser = _Parser(prog=action.name, add_help=False)
    for p in action.params:
        if p.required:
            # Join extra words so an unquoted multi-word query still works.
            parser.add_argument(p.name, nargs="+" if p.type is str else None)
        else:
            parser.add_argument(f"--{p.name}", dest=p.name, default=None)
    parser.add_argument("--backend", choices=[b[0] for b in action.backends] +
                        (["public-web"] if action.public_web else []), default=None)
    parser.add_argument("--timeout", type=float, default=action.timeout or DEFAULT_TIMEOUT)
    ns = vars(parser.parse_args(list(args)))
    for p in action.params:
        if p.required and p.type is str and isinstance(ns.get(p.name), list):
            ns[p.name] = " ".join(ns[p.name])
    return ns


def _cmd_action(channel: Channel, args: Sequence[str]) -> int:
    if not args or args[0].startswith("-"):
        valid = ", ".join(a.name for a in channel.actions)
        return _bad_input(channel.name, None, f"missing action for {channel.name}; valid: {valid}")
    action = find_action(channel, args[0])
    if action is None:
        # Let run_action produce the standard unknown-action envelope.
        return _emit(run_action(channel, args[0], {}))
    try:
        ns = _parse_action_args(action, args[1:])
    except _ArgError as exc:
        return _bad_input(channel.name, action.name, f"{exc}; usage: {_usage(channel, action)}")
    timeout = cast(float, ns.pop("timeout"))
    backend = cast(Optional[str], ns.pop("backend"))
    return _emit(run_action(channel, action.name, ns, timeout=timeout, only_backend=backend))


def _cmd_diff(args: Sequence[str]) -> int:
    parser = _Parser(prog="diff", add_help=False)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--key", choices=("url", "title"), default="url")
    try:
        ns = parser.parse_args(list(args))
        from agent_reach.snapshot_diff import SnapshotError, compare_snapshots
        return _emit(compare_snapshots(ns.before, ns.after, key=ns.key))
    except _ArgError as exc:
        return _emit({"ok": False, "command": "diff", "error": str(exc)})
    except SnapshotError as exc:
        return _emit({"ok": False, "command": "diff", "error": str(exc)})


def main(argv: Sequence[str]) -> int:
    global _SHOW_NOTICE

    if not argv or argv[0] in ("help", "-h", "--help"):
        sys.stdout.write(HELP)
        return 0
    from . import tools

    tools.extend_path()
    _SHOW_NOTICE = argv[0] != "update"
    _apply_saved_proxy()
    head, rest = argv[0], argv[1:]
    if head == "diff":
        return _cmd_diff(rest)
    if head == "channels":
        return _cmd_channels(rest)
    if head == "check":
        return _cmd_check(rest)
    if head == "read":
        return _cmd_read(rest)
    if head == "login":
        return _cmd_login(rest)
    if head == "logout":
        return _cmd_logout(rest)
    if head == "browser":
        return _cmd_browser(rest)
    if head == "doctor":
        return _cmd_doctor(rest)
    if head == "skill":
        return _cmd_skill(rest)
    if head in _MANAGEMENT:
        return _cmd_management(head, rest)
    channel = _channel(head)
    if channel is None:
        return _bad_input(None, head, f"unknown command or channel: {head}; run `agent-reach help`")
    return _cmd_action(channel, rest)

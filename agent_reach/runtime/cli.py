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
  --backend public-web                  public web route only
  --backend <name>                      force one channel backend

For humans:
  agent-reach setup [--text]              install helper tools / link skill
  agent-reach add <channel>               install an optional channel
  agent-reach remove <channel>            remove one
  agent-reach login <channel>             sign in yourself in the isolated browser
  agent-reach logout <channel>            clear that site's saved session
  agent-reach browser ...                 manage login browser
  agent-reach doctor [--text]             diagnose
  agent-reach check [channels...]          lightweight connectivity probe
  agent-reach update [--check]             update and optionally check for a newer release
  agent-reach uninstall                    preview removal; --yes applies
  agent-reach configure <key>              set a secret interactively; never paste it into chat
  agent-reach version                      show version

All channel commands print one JSON object: {ok, channel, action, items, meta, error}.
"""

# [File content intentionally omitted in this call. Use source file text exactly if retrying.]
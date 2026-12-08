"""Private persistence and execution helpers for saved Spy Agent searches."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_reach.runtime import state
from agent_reach.utils.paths import (
    PrivatePathError,
    atomic_write_private_text,
    ensure_no_symlink_path,
    make_private_dir,
    read_small_text_no_follow,
)

MAX_SEARCHES = 100
MAX_SNAPSHOTS = 12
MAX_STORE_BYTES = 4 * 1024 * 1024
MAX_RESULT_ITEMS = 80
MAX_TEXT_CHARS = 1200
_ID = re.compile(r"^[a-f0-9]{32}$")


class WatchError(ValueError):
    """Saved-search input or storage is invalid."""


def _root() -> Path:
    root = state.root() / "watches"
    make_private_dir(root)
    return root


def _path(watch_id: str) -> Path:
    if not isinstance(watch_id, str) or not _ID.fullmatch(watch_id):
        raise WatchError("invalid saved-search id")
    root = _root()
    path = root / f"{watch_id}.json"
    ensure_no_symlink_path(path, "saved-search path")
    return path


def _read(path: Path) -> dict[str, Any]:
    try:
        raw = read_small_text_no_follow(path, max_bytes=MAX_STORE_BYTES)
        if raw is None:
            raise WatchError("saved search not found")
        data = json.loads(raw)
    except WatchError:
        raise
    except (OSError, ValueError, PrivatePathError) as exc:
        raise WatchError(f"could not read saved search: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not _ID.fullmatch(data["id"]):
        raise WatchError("saved search data is invalid")
    if not isinstance(data.get("snapshots", []), list) or not isinstance(data.get("params", {}), dict):
        raise WatchError("saved search data is invalid")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    try:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > MAX_STORE_BYTES:
            if isinstance(data.get("snapshots"), list) and data["snapshots"]:
                data["snapshots"] = data["snapshots"][-1:]
                data["latest"] = data["snapshots"][-1]
                encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if len(encoded.encode("utf-8")) > MAX_STORE_BYTES:
                raise WatchError("saved search results exceed the local size limit")
        atomic_write_private_text(path, encoded)
    except (OSError, ValueError, PrivatePathError) as exc:
        raise WatchError(f"could not securely save search: {exc}") from exc


def _entry(data: dict[str, Any]) -> dict[str, Any]:
    return {key: data.get(key) for key in ("id", "name", "channel", "action", "params", "created_at", "updated_at", "last_run", "result_count", "change_count", "monitor_enabled", "monitor_interval_seconds", "next_run")}


def list_watches() -> list[dict[str, Any]]:
    entries = []
    try:
        files = sorted(path for path in _root().glob("*.json")
                       if _ID.fullmatch(path.stem) and not path.is_symlink())
        for path in files[:MAX_SEARCHES]:
            try:
                entries.append(_entry(_read(path)))
            except WatchError:
                continue
    except OSError as exc:
        raise WatchError(f"could not list saved searches: {exc}") from exc
    return sorted(entries, key=lambda entry: entry.get("updated_at") or "", reverse=True)


def get_watch(watch_id: str) -> dict[str, Any]:
    return _read(_path(watch_id))


def save_watch(name: str, channel: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
    name = " ".join(str(name).split())[:100]
    if not name:
        raise WatchError("name is required")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", channel):
        raise WatchError("invalid channel name")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", action):
        raise WatchError("invalid action name")
    if not isinstance(params, dict) or len(json.dumps(params, ensure_ascii=False)) > 12000:
        raise WatchError("invalid or oversized search parameters")
    entries = list_watches()
    if len(entries) >= MAX_SEARCHES:
        raise WatchError(f"saved-search limit reached ({MAX_SEARCHES})")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data = {"id": uuid.uuid4().hex, "name": name, "channel": channel, "action": action,
            "params": params, "created_at": now, "updated_at": now, "last_run": None,
            "result_count": 0, "change_count": 0, "snapshots": [], "latest": None,
            "monitor_enabled": False, "monitor_interval_seconds": None, "next_run": None}
    _write(_path(data["id"]), data)
    return _entry(data)


def delete_watch(watch_id: str) -> bool:
    path = _path(watch_id)
    _read(path)
    path.unlink()
    return True


def record_run(watch_id: str, result: dict[str, Any]) -> dict[str, Any]:
    path = _path(watch_id)
    data = _read(path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    old = data.get("latest")
    changes: list[dict[str, Any]] = []
    if old is not None:
        old_items = old.get("items", []) if isinstance(old, dict) else []
        new_items = result.get("items", []) if isinstance(result, dict) else []
        identity = "url" if old_items and all(isinstance(item, dict) and item.get("url") for item in old_items + new_items) else "title"
        if not all(isinstance(item, dict) and isinstance(item.get(identity), (str, int, float))
                   and str(item.get(identity)).strip() for item in old_items + new_items):
            changes = [{"kind": "uncomparable", "message": f"items do not all have a stable {identity}"}]
        else:
            old_by_id = {str(item[identity]).strip(): item for item in old_items}
            new_by_id = {str(item[identity]).strip(): item for item in new_items}
            if len(old_by_id) != len(old_items) or len(new_by_id) != len(new_items):
                changes = [{"kind": "uncomparable", "message": f"duplicate {identity} values"}]
            else:
                changes = [{"kind": "added", identity: key} for key in sorted(new_by_id.keys() - old_by_id.keys())]
                changes += [{"kind": "removed", identity: key} for key in sorted(old_by_id.keys() - new_by_id.keys())]
                changes += [{"kind": "changed", identity: key,
                             "fields": sorted(field for field in old_by_id[key].keys() | new_by_id[key].keys()
                                               if old_by_id[key].get(field) != new_by_id[key].get(field))}
                            for key in sorted(old_by_id.keys() & new_by_id.keys())
                            if old_by_id[key] != new_by_id[key]]
    raw_items = result.get("items", [])
    compact_items = []
    if isinstance(raw_items, list):
        for item in raw_items[:MAX_RESULT_ITEMS]:
            if not isinstance(item, dict):
                continue
            compact = {key: item[key] for key in ("url", "title", "author", "published_at", "text")
                       if isinstance(item.get(key), (str, int, float))}
            if "text" in compact:
                compact["text"] = str(compact["text"])[:MAX_TEXT_CHARS]
            compact_items.append(compact)
    changes = changes[:MAX_RESULT_ITEMS * 2]
    snapshot = {"at": now, "ok": bool(result.get("ok")), "items": compact_items,
                "error": result.get("error"), "meta": result.get("meta", {}), "changes": changes}
    snapshots = list(data.get("snapshots", []))
    snapshots.append(snapshot)
    data["snapshots"] = snapshots[-MAX_SNAPSHOTS:]
    data["latest"] = snapshot
    data["last_run"] = now
    data["updated_at"] = now
    data["result_count"] = len(snapshot["items"]) if isinstance(snapshot["items"], list) else 0
    data["change_count"] = sum(change.get("kind") in {"added", "removed", "changed"} for change in changes)
    _write(path, data)
    return {**_entry(data), "latest": snapshot, "snapshots": data["snapshots"]}


def validate_watch(channel: str, action: str, params: dict) -> dict[str, Any]:
    from agent_reach.channels import get_all_channels
    from agent_reach.runtime.dispatch import validate_action
    from agent_reach.runtime.result import ReachError

    ch = next((item for item in get_all_channels() if item.name == channel), None)
    if ch is None:
        raise WatchError(f"unknown channel: {channel}")
    try:
        _, clean = validate_action(ch, action, params)
    except ReachError as exc:
        raise WatchError(exc.message) from exc
    return clean


def configure_schedule(watch_id: str, interval_seconds: int | None) -> dict[str, Any]:
    if interval_seconds is not None and interval_seconds not in {3600, 21600, 86400}:
        raise WatchError("monitor interval must be 1, 6, or 24 hours")
    path = _path(watch_id)
    data = _read(path)
    data["monitor_interval_seconds"] = interval_seconds
    data["monitor_enabled"] = interval_seconds is not None
    data["next_run"] = (datetime.now(timezone.utc).timestamp() + interval_seconds
                        if interval_seconds is not None else None)
    data["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _write(path, data)
    return _entry(data) | {"monitor_enabled": data["monitor_enabled"],
                           "monitor_interval_seconds": data["monitor_interval_seconds"],
                           "next_run": data["next_run"]}

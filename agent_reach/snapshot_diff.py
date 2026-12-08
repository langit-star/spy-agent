"""Compare two saved Agent Reach JSON snapshots without contacting any service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_SNAPSHOT_BYTES = 10 * 1024 * 1024


class SnapshotError(ValueError):
    """An input snapshot cannot be safely compared."""


def _load_items(path: str | Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    try:
        if file_path.stat().st_size > MAX_SNAPSHOT_BYTES:
            raise SnapshotError(f"snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes: {file_path}")
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except SnapshotError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"cannot read JSON snapshot {file_path}: {exc}") from exc

    if isinstance(data, dict):
        items = data.get("items")
    else:
        items = data
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise SnapshotError(f"{file_path} must be an array of objects or an envelope with an items array")
    return items


def _index(items: list[dict[str, Any]], key: str, path: str | Path) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for item in items:
        value = item.get(key)
        if not isinstance(value, (str, int, float)) or not str(value).strip():
            raise SnapshotError(f"every item in {path} must have a non-empty {key!r} field")
        identity = str(value).strip()
        if identity in indexed:
            raise SnapshotError(f"duplicate {key!r} value {identity!r} in {path}; choose a unique key")
        indexed[identity] = item
    return indexed


def compare_snapshots(before_path: str | Path, after_path: str | Path, key: str = "url") -> dict[str, Any]:
    """Return stable added/removed/changed identities, not full item contents."""
    if key not in {"url", "title"}:
        raise SnapshotError("key must be 'url' or 'title'")
    before = _index(_load_items(before_path), key, before_path)
    after = _index(_load_items(after_path), key, after_path)
    old_ids, new_ids = set(before), set(after)
    changed = []
    for identity in sorted(old_ids & new_ids):
        old_fields, new_fields = before[identity], after[identity]
        fields = sorted(
            field for field in old_fields.keys() | new_fields.keys()
            if old_fields.get(field) != new_fields.get(field)
        )
        if fields:
            changed.append({key: identity, "fields": fields})
    return {
        "ok": True,
        "command": "diff",
        "identity_key": key,
        "summary": {
            "before": len(before),
            "after": len(after),
            "added": len(new_ids - old_ids),
            "removed": len(old_ids - new_ids),
            "changed": len(changed),
            "unchanged": len(old_ids & new_ids) - len(changed),
        },
        "added": [{key: identity} for identity in sorted(new_ids - old_ids)],
        "removed": [{key: identity} for identity in sorted(old_ids - new_ids)],
        "changed": changed,
    }

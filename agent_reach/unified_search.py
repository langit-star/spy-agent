"""Run one query across several channels' `search` action and merge the results.

Spy Agent's edge over upstream Agent Reach is watching the signal over time, so
a single cross-channel search that returns one diffable snapshot is the natural
companion to `diff`. Each merged item is tagged with its `source` channel and
deduplicated by canonical URL/title so the same link found on two platforms is
not double-counted.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agent_reach.channels import get_all_channels
from agent_reach.runtime.dispatch import DEFAULT_TIMEOUT, run_action
from agent_reach.runtime.result import SCHEMA_VERSION


def _canonical(value: Optional[str]) -> str:
    """Normalize a URL/title into a dedup key (scheme/host casing, trailing junk)."""
    if not value:
        return ""
    text = str(value).strip()
    # Drop fragment and query so ?utm_... variants collapse together.
    for sep in ("#", "?"):
        text = text.split(sep, 1)[0]
    return text.rstrip("/").lower()


def _search_params(channel, query: str, limit: int) -> Dict[str, Any]:
    action = next((a for a in channel.actions if a.name == "search"), None)
    params: Dict[str, Any] = {"query": query}
    if action is not None and any(p.name == "limit" for p in action.params):
        params["limit"] = limit
    return params


def search_unified(
    query: str,
    *,
    channels: Optional[str] = None,
    limit: int = 5,
    timeout: float = DEFAULT_TIMEOUT,
    include_errors: bool = False,
    default_only: bool = True,
) -> Dict[str, Any]:
    """Search many channels at once and return one merged, source-tagged snapshot.

    Args:
        query: the search terms.
        channels: comma-separated channel names to restrict to; None = auto-select.
        limit: per-channel result limit.
        timeout: per-channel timeout in seconds.
        include_errors: also return the per-channel error envelopes.
        default_only: when auto-selecting, only include `default`-level channels
            (no login needed). Set False (or pass `channels`) to include optional
            and experimental channels too.

    Returns an envelope-shaped dict whose `items` are ready for `spy-agent diff`.
    """
    searchable = [ch for ch in get_all_channels() if any(a.name == "search" for a in ch.actions)]

    if channels:
        wanted = {c.strip() for c in channels.split(",") if c.strip()}
        searchable = [ch for ch in searchable if ch.name in wanted]
    elif default_only:
        searchable = [ch for ch in searchable if ch.level == "default"]

    items: List[Dict[str, Any]] = []
    seen: set[str] = set()
    sources: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for ch in searchable:
        result = run_action(ch, "search", _search_params(ch, query, limit), timeout=timeout)
        if result.get("ok"):
            for item in result.get("items") or []:
                if not isinstance(item, dict):
                    continue
                key = _canonical(item.get("url")) or _canonical(item.get("title"))
                if key:
                    if key in seen:
                        continue
                    seen.add(key)
                merged = dict(item)
                merged["source"] = ch.name
                items.append(merged)
            sources.append({"channel": ch.name, "ok": True, "count": len(result.get("items") or [])})
        else:
            err = result.get("error") or {}
            sources.append(
                {
                    "channel": ch.name,
                    "ok": False,
                    "code": err.get("code"),
                    "message": err.get("message"),
                }
            )
            if include_errors:
                errors.append({"channel": ch.name, **err})

    return {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "command": "search",
        "query": query,
        "limit": limit,
        "items": items,
        "sources": sources,
        "errors": errors,
        "meta": {"total": len(items), "channels": len(sources)},
    }

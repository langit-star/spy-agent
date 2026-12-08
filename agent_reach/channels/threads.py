# -*- coding: utf-8 -*-
"""Threads — read-only search and post reading via the public web app.

Threads has no official public read API. This channel talks to the same
endpoints the website uses: it loads the search page to obtain the ``lsd``
token + cookies, then calls the internal GraphQL search, and falls back to the
embedded ``window.__THREADS_DATA__`` blob when the GraphQL call yields nothing.

Because the endpoint shape changes without notice and the site is aggressively
anti-bot, this channel is **experimental**: it is excluded from the default
`spy-agent search` run and only used when named explicitly or with `--all`.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote

from agent_reach.runtime.result import (
    BAD_INPUT,
    PLATFORM_BLOCKED,
    RATE_LIMITED,
    UPSTREAM_BROKEN,
    ReachError,
    make_item,
    unix_to_iso,
)
from agent_reach.runtime.run import http_request
from agent_reach.utils.url import host_matches

from .base import Action, Channel, Param

_BASE = "https://www.threads.net"
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_IG_APP_ID = "238260118697367"
# doc_id for the text-search query. These IDs rotate; update if search breaks.
_SEARCH_DOC_ID = "7395758902228658"
_LSD_RE = re.compile(r'(?:lsd|LSD)"?\s*[:=]\s*"?([A-Za-z0-9:_-]{8,})')
_PERMALINK_HOST_RE = re.compile(r"https?://(?:www\.)?threads\.net/(?:@|t/)")


def _headers(lsd: Optional[str] = None, cookie: str = "") -> Dict[str, str]:
    headers = {
        "User-Agent": _UA,
        "Accept": "application/json, text/plain, */*",
        "Origin": _BASE,
        "Referer": f"{_BASE}/",
        "X-IG-App-ID": _IG_APP_ID,
        "X-FB-Friendly-Name": "TextSearchQuery",
    }
    if lsd:
        headers["X-FB-LSD"] = lsd
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _extract_lsd_and_cookie(html: str) -> tuple[str, str]:
    """Pull the cross-site token and Set-Cookie payload from the search page."""
    m = _LSD_RE.search(html)
    lsd = m.group(1) if m else ""
    cookies = re.findall(r"set-cookie:\s*([^;]+)", html, re.IGNORECASE)
    cookie = "; ".join(cookies)
    return lsd, cookie


def _parse_threads_html(html: str) -> Optional[dict]:
    """Best-effort extraction of the embedded ``window.__THREADS_DATA__`` blob."""
    marker = "window.__THREADS_DATA__ = "
    idx = html.find(marker)
    if idx == -1:
        return None
    start = idx + len(marker)
    end = html.find("</script>", start)
    blob = html[start:end] if end != -1 else html[start:]
    blob = blob.strip().rstrip(";")
    try:
        return json.loads(blob)
    except (ValueError, json.JSONDecodeError):
        return None


def _looks_like_post(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    if not isinstance(node.get("permalink"), str) or not _PERMALINK_HOST_RE.search(node["permalink"]):
        return False
    if not isinstance(node.get("user"), dict):
        return False
    return "caption" in node or "text" in node


def _find_posts(obj: Any, *, _depth: int = 0, _seen: Optional[set] = None) -> List[dict]:
    """Recursively collect post-shaped dicts, resilient to response-shape changes."""
    if _seen is None:
        _seen = set()
    if _depth > 12 or not isinstance(obj, (dict, list)):
        return []
    found: List[dict] = []
    if isinstance(obj, dict):
        if _looks_like_post(obj) and id(obj) not in _seen:
            _seen.add(id(obj))
            found.append(obj)
        items: Iterable[Any] = obj.values()
    else:
        items = obj
    for child in items:
        found.extend(_find_posts(child, _depth=_depth + 1, _seen=_seen))
    return found


def _to_item(post: dict) -> dict:
    user = post.get("user") or {}
    text = post.get("caption") or post.get("text") or ""
    raw = {
        k: post.get(k)
        for k in ("like_count", "view_count", "reply_count", "quote_count", "reposts_count", "id", "taken_at")
        if k in post
    }
    return make_item(
        title=(text or "").strip().splitlines()[0][:160] or None,
        url=post.get("permalink"),
        author=user.get("username") or user.get("full_name"),
        published_at=unix_to_iso(post.get("taken_at")),
        text=(text or "").strip() or None,
        raw=raw,
    )


def _posts_from_payload(payload: Any) -> List[dict]:
    posts = _find_posts(payload)
    items: List[dict] = []
    seen_urls: set[str] = set()
    for post in posts:
        url = post.get("permalink")
        if url in seen_urls:
            continue
        seen_urls.add(url)
        items.append(_to_item(post))
    return items


class ThreadsChannel(Channel):
    name = "threads"
    description = "Threads（Meta）帖子搜索与阅读（实验性，无官方公开 API）"

    level = "experimental"
    actions = (
        Action(
            "search",
            "Search public Threads posts",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("threads-web", "_search"),),
            live_test={"query": "ai agent", "limit": 2},
        ),
        Action(
            "read",
            "Read a single Threads post",
            (Param("target", "threads.net post URL"),),
            (("threads-web", "_read"),),
            live_test={"target": "https://www.threads.net/@threads"},
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "threads.net")

    # ── backends ──

    def _load_page(self, path: str, timeout: float) -> tuple[bytes, str, str]:
        try:
            body = http_request(f"{_BASE}{path}", timeout=timeout, headers=_headers())
        except ReachError as exc:
            code = exc.code
            if "403" in (exc.message or "") or "block" in (exc.message or "").lower():
                code = PLATFORM_BLOCKED
            if "429" in (exc.message or "") or "rate" in (exc.message or "").lower():
                code = RATE_LIMITED
            raise ReachError(code, exc.message, hint=exc.hint) from None
        html = body.decode("utf-8", errors="replace")
        lsd, cookie = _extract_lsd_and_cookie(html)
        return body, lsd, cookie

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        _, lsd, cookie = self._load_page(f"/search?q={quote(query)}", timeout)
        variables = json.dumps({"q": query, "first": limit})
        body = f"lsd={lsd}&variables={quote(variables)}&doc_id={_SEARCH_DOC_ID}".encode("utf-8")
        try:
            raw = http_request(
                f"{_BASE}/api/graphql?doc_id={_SEARCH_DOC_ID}",
                timeout=timeout,
                data=body,
                headers=_headers(lsd, cookie),
                # form-encoded POST
            ).decode("utf-8", errors="replace")
        except ReachError as exc:
            if exc.code in (PLATFORM_BLOCKED, RATE_LIMITED):
                raise
            # GraphQL path failed (shape change / blocked) → try the embedded blob.
            blob = _parse_threads_html(
                http_request(f"{_BASE}/search?q={quote(query)}", timeout=timeout,
                             headers=_headers()).decode("utf-8", errors="replace")
            )
            if not blob:
                raise ReachError(UPSTREAM_BROKEN, f"Threads search returned no parseable data: {exc.message}")
            items = _posts_from_payload(blob)
            if not items:
                raise ReachError(UPSTREAM_BROKEN, "Threads search returned no posts")
            return items[:limit]
        try:
            payload = json.loads(raw)
        except (ValueError, json.JSONDecodeError):
            blob = _parse_threads_html(
                http_request(f"{_BASE}/search?q={quote(query)}", timeout=timeout,
                             headers=_headers()).decode("utf-8", errors="replace")
            )
            payload = blob or {}
        items = _posts_from_payload(payload)
        if not items:
            raise ReachError(UPSTREAM_BROKEN, "Threads search returned no posts")
        return items[:limit]

    def _read(self, *, target: str, timeout: float) -> list:
        if not self.can_handle(target):
            raise ReachError(BAD_INPUT, "target must be a threads.net URL")
        _, lsd, cookie = self._load_page(f"/{target.split('threads.net/', 1)[-1]}", timeout)
        try:
            raw = http_request(target, timeout=timeout, headers=_headers(lsd, cookie)).decode("utf-8", errors="replace")
        except ReachError as exc:
            if exc.code in (PLATFORM_BLOCKED, RATE_LIMITED):
                raise
            raise ReachError(UPSTREAM_BROKEN, f"could not read Threads post: {exc.message}") from None
        blob = _parse_threads_html(raw)
        items = _posts_from_payload(blob) if blob else []
        # The post page may embed the thread as a single item.
        if not items:
            m = re.search(r'"permalink":"(https://www\.threads\.net/[^"]+)"', raw)
            if m:
                items = [make_item(url=m.group(1), text=None)]
        if not items:
            raise ReachError(UPSTREAM_BROKEN, "could not extract the Threads post")
        return items[:1]

"""Shared test doubles: a fake web, and the web rules the suite would provide."""

from __future__ import annotations

import json
from urllib.parse import unquote

from medlookup_monitor.http_client import JsonResponse, WebRules


def rules() -> WebRules:
    def is_blocked(status, headers, body):
        return f"HTTP {status}" if status in (403, 429, 503) else None
    # The real headers (the honest User-Agent) come from the suite; test_suite_bridge checks them.
    return WebRules(headers=lambda: {"X-Test-Headers": "from-the-suite"},
                    is_blocked=is_blocked,
                    retry_after_seconds=lambda h: float(h["Retry-After"]) if "Retry-After" in h else None)


class FakeWeb:
    """get_json(url, login=None) answered from a list of (substring, JsonResponse) routes.
    Records every request, decoded, for the tests to inspect."""

    def __init__(self, routes=None):
        self.routes = list(routes or [])
        self.calls: list[tuple[str, tuple | None]] = []

    def add(self, fragment: str, data=None, status: int = 200, blocked=None) -> None:
        self.routes.append((fragment, JsonResponse(status, data, blocked)))

    def get_json(self, url: str, login=None) -> JsonResponse:
        decoded = unquote(url)
        self.calls.append((decoded, login))
        for fragment, resp in self.routes:
            if fragment in decoded:
                return resp
        return JsonResponse(404, {"error": {"code": "NOT_FOUND"}})


def counts(*pairs) -> dict:
    return {"results": [{"term": t, "count": c} for t, c in pairs]}


def load(text: str):
    return json.loads(text)

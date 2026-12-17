"""Polite JSON requests, following the suite's rule for visiting websites.

Every request names the tool honestly (the User-Agent comes from the suite's core/web.py),
waits at least 2 seconds between requests to the same host, honors a 429's Retry-After once,
and reports a firewall block as a block, never as "nothing found".

The suite's own fetch() can't send a login header, which the MedLookup report needs, so this
small client sends its own requests but takes headers and block detection from the suite.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

_log = logging.getLogger(__name__)

MIN_PAUSE_SECONDS = 2.0     # between requests to one host (web-requests rule)
MAX_BODY = 20 * 1024 * 1024


@dataclass
class JsonResponse:
    status: int                      # 0 when the host couldn't be reached
    data: Any = None                 # parsed JSON, when there was some
    blocked: str | None = None       # the reason, when a firewall refused the request
    error: str = ""                  # why there's no usable answer

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and self.data is not None and not self.blocked


@dataclass
class WebRules:
    """What the suite's core/web.py provides (through suite_bridge in real runs)."""
    headers: Callable[[], dict[str, str]]
    is_blocked: Callable[[int, Mapping[str, str], bytes], str | None]
    retry_after_seconds: Callable[[Mapping[str, str]], float | None]


class HttpClient:
    def __init__(self, rules: WebRules, timeout: float = 30,
                 opener: Callable[..., Any] = urllib.request.urlopen,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.rules = rules
        self.timeout = timeout
        self._open = opener
        self._sleep = sleep
        self._clock = clock
        self._last: dict[str, float] = {}

    def _pause(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            wait = MIN_PAUSE_SECONDS - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._clock()

    def _once(self, url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes, str]:
        self._pause(urlsplit(url).netloc.lower())
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with self._open(request, timeout=self.timeout) as resp:   # TLS verified (default context)
                return resp.status, dict(resp.headers.items()), resp.read(MAX_BODY), ""
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(MAX_BODY)
            except OSError:
                body = b""   # safe to ignore: the status alone says what happened
            finally:
                exc.close()
            return exc.code, dict(exc.headers.items()) if exc.headers else {}, body, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return 0, {}, b"", str(getattr(exc, "reason", exc))[:300]

    def get_json(self, url: str, login: tuple[str, str] | None = None) -> JsonResponse:
        """GET a JSON address. login is (username, application password) for WordPress;
        it travels only in the Authorization header and is never logged."""
        headers = {**self.rules.headers(), "Accept": "application/json"}
        if login:
            token = base64.b64encode(f"{login[0]}:{login[1]}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"

        status, got, body, error = self._once(url, headers)
        if status == 429:
            wait = self.rules.retry_after_seconds(got)
            wait = MIN_PAUSE_SECONDS if wait is None else wait
            _log.info("429 from %s: waiting %.0f s, then one retry", urlsplit(url).netloc, wait)
            self._sleep(wait)
            status, got, body, error = self._once(url, headers)
        if status == 0:
            return JsonResponse(0, error=error or "no answer")
        blocked = self.rules.is_blocked(status, got, body)
        try:
            data = json.loads(body.decode("utf-8")) if body else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = None
            error = "the answer wasn't JSON"
        return JsonResponse(status, data, blocked, error)

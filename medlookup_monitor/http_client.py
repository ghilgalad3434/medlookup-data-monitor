"""Polite JSON requests, following the suite's rule for visiting websites.

Every request names the tool honestly (the User-Agent comes from the suite's core/web.py),
waits at least 2 seconds between requests to the same host, honors a 429's Retry-After once,
and reports a firewall block as a block, never as "nothing found".

The suite's own fetch() can't send a login header, which the MedLookup report needs, so this
small client sends its own requests but takes headers and block detection from the suite.
"""

from __future__ import annotations

import base64
import html
import json
import logging
import re
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

_log = logging.getLogger(__name__)

MIN_PAUSE_SECONDS = 2.0     # between requests to one host (web-requests rule)
MAX_BODY = 20 * 1024 * 1024
PREVIEW_CHARS = 200
_TITLE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r"<script.*?</script>|<style.*?</style>|<[^>]+>", re.IGNORECASE | re.DOTALL)


@dataclass
class JsonResponse:
    status: int                      # 0 when the host couldn't be reached
    data: Any = None                 # parsed JSON, when there was some
    blocked: str | None = None       # the reason, when a firewall refused the request
    error: str = ""                  # why there's no usable answer
    content_type: str = ""
    final_url: str = ""              # where redirects ended
    preview: str = ""                # what a non-JSON answer said, as short plain text

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and self.data is not None and not self.blocked


@dataclass
class WebRules:
    """What the suite's core/web.py provides (through suite_bridge in real runs)."""
    headers: Callable[[], dict[str, str]]
    is_blocked: Callable[[int, Mapping[str, str], bytes], str | None]
    retry_after_seconds: Callable[[Mapping[str, str]], float | None]


class UnpackError(ValueError):
    pass


def unpack(body: bytes, encoding: str) -> bytes:
    """Undo Content-Encoding. The suite's headers accept gzip and deflate, so servers
    (WordPress behind LiteSpeed, openFDA, data.cms.gov) send them compressed. Unpacking stops
    at MAX_BODY, so a small compressed answer can't fill the memory."""
    encoding = encoding.lower().strip()
    if encoding in ("", "identity"):
        return body
    if encoding not in ("gzip", "x-gzip", "deflate"):
        raise UnpackError(f"it came compressed as {encoding!r}, which this tool didn't ask for")
    # wbits: 16+ for gzip; for deflate, zlib-wrapped first and raw deflate (sent by some servers) next.
    tries = (16 + zlib.MAX_WBITS,) if encoding != "deflate" else (zlib.MAX_WBITS, -zlib.MAX_WBITS)
    for wbits in tries:
        try:
            unpacker = zlib.decompressobj(wbits)
            out = unpacker.decompress(body, MAX_BODY)
            if unpacker.unconsumed_tail:
                raise UnpackError(f"it unpacks to more than {MAX_BODY // (1024 * 1024)} MB")
            return out + unpacker.flush()
        except zlib.error as exc:
            last = exc
    raise UnpackError(f"couldn't unpack its {encoding} compression ({last})")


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

    def _once(self, url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes, str, str]:
        self._pause(urlsplit(url).netloc.lower())
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with self._open(request, timeout=self.timeout) as resp:   # TLS verified (default context)
                final = resp.geturl() if hasattr(resp, "geturl") else url
                return resp.status, dict(resp.headers.items()), resp.read(MAX_BODY), "", final
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(MAX_BODY)
            except OSError:
                body = b""   # safe to ignore: the status alone says what happened
            finally:
                exc.close()
            return exc.code, dict(exc.headers.items()) if exc.headers else {}, body, "", url
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return 0, {}, b"", str(getattr(exc, "reason", exc))[:300], url

    def get_json(self, url: str, login: tuple[str, str] | None = None) -> JsonResponse:
        """GET a JSON address. login is (username, application password) for WordPress;
        it travels only in the Authorization header and is never logged."""
        headers = {**self.rules.headers(), "Accept": "application/json"}
        if login:
            token = base64.b64encode(f"{login[0]}:{login[1]}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"

        status, got, body, error, final = self._once(url, headers)
        if status == 429:
            wait = self.rules.retry_after_seconds(got)
            wait = MIN_PAUSE_SECONDS if wait is None else wait
            _log.info("429 from %s: waiting %.0f s, then one retry", urlsplit(url).netloc, wait)
            self._sleep(wait)
            status, got, body, error, final = self._once(url, headers)
        if status == 0:
            return JsonResponse(0, error=error or "no answer", final_url=final)
        content_type = _header(got, "content-type")
        try:
            body = unpack(body, _header(got, "content-encoding"))
        except UnpackError as exc:
            return JsonResponse(status, None, self.rules.is_blocked(status, got, b""),
                                f"the answer couldn't be read: {exc}", content_type, final)
        # After unpacking: block detection also reads the page's text (challenge pages).
        blocked = self.rules.is_blocked(status, got, body)
        preview = ""
        try:
            # utf-8-sig: a byte-order mark before the JSON (from a plugin file) is harmless.
            data = json.loads(body.decode("utf-8-sig")) if body else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = None
            error = "the answer wasn't JSON"
            preview = describe(body)
        return JsonResponse(status, data, blocked, error, content_type, final, preview)


def _header(headers: Mapping[str, str], name: str) -> str:
    return next((v for k, v in headers.items() if k.lower() == name), "")


def describe(body: bytes) -> str:
    """A non-JSON answer in a few words, for the log and the issue: the page title, then the
    start of its text. It comes from the site, never from us, so it holds no password."""
    title = _TITLE.search(body[:200_000])
    text = body[:200_000].decode("utf-8", "replace")
    if text.count("\ufffd") > len(text) // 20:
        return f"unreadable data ({len(body):,} bytes)"
    plain = " ".join(html.unescape(_TAGS.sub(" ", text)).split())
    if title:
        name = " ".join(html.unescape(title.group(1).decode("utf-8", "replace")).split())
        plain = f'page titled "{name}": {plain}'
    return plain[:PREVIEW_CHARS]

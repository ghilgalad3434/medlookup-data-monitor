"""The MedLookup report: what the plugin knows about its own data.

GET <site>/wp-json/medlookup/v1/report, with an application password for a user who can
edit others' drugs (administrators by default). Needs MedLookup 1.5.0 or later.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .http_client import JsonResponse
from .names import name_keys

REPORT_PATH = "/wp-json/medlookup/v1/report"
DATA_CHECK_PATH = "/wp-admin/edit.php?post_type=drug&page=rankd-mlk-data-check"
MISSED_PATH = "/wp-admin/edit.php?post_type=drug&page=rankd-mlk-missed"


@dataclass
class Drug:
    id: int
    generic_en: str
    generic_es: str
    us_status: str
    latam_status: str
    schedule: str
    edit_url: str
    brands: dict[str, list[str]] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.generic_en or self.generic_es or f"drug #{self.id}"

    def keys(self) -> set[tuple[str, ...]]:
        return (name_keys(self.generic_en, whole_aliases=False)
                | name_keys(self.generic_es, whole_aliases=False))


@dataclass
class MissedSearch:
    term: str
    hits: int
    last_seen: str


@dataclass
class SiteReport:
    site: str
    plugin_version: str
    drugs: list[Drug]
    check_types: dict[str, dict]
    check_counts: dict[str, int]
    issues: list[dict]
    missed: list[MissedSearch]

    def all_keys(self) -> dict[tuple[str, ...], Drug]:
        found: dict[tuple[str, ...], Drug] = {}
        for drug in self.drugs:
            for key in drug.keys():
                found.setdefault(key, drug)
        return found


class SiteError(RuntimeError):
    """The report couldn't be read. .kind is 'login', 'permission', 'plugin', 'blocked' or
    'unreachable', so the runner can say what to fix."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _brands(value) -> dict[str, list[str]]:
    # PHP sends an empty array as [] and a filled one as {"MX": [...]}.
    if not isinstance(value, dict):
        return {}
    return {str(k): [str(b) for b in v] for k, v in value.items() if isinstance(v, list)}


def parse_report(data: dict) -> SiteReport:
    if not isinstance(data, dict) or not isinstance(data.get("drugs"), list):
        raise SiteError("plugin", "The report isn't in the expected format; is MedLookup 1.5.0 or later?")
    drugs = [Drug(_int(d.get("id")), str(d.get("generic_en") or "").strip(),
                  str(d.get("generic_es") or "").strip(), str(d.get("rx_status_US") or "").strip(),
                  str(d.get("rx_status_latam") or "").strip(),
                  str(d.get("controlled_schedule_US") or "").strip(), str(d.get("edit_url") or ""),
                  _brands(d.get("brands")))
             for d in data["drugs"] if isinstance(d, dict)]
    missed = [MissedSearch(str(m.get("term", "")), _int(m.get("hits")), str(m.get("last_seen", "")))
              for m in data.get("missed_searches") or [] if isinstance(m, dict) and m.get("term")]
    return SiteReport(str(data.get("site") or ""), str(data.get("plugin_version") or ""), drugs,
                      dict(data.get("check_types") or {}),
                      {k: _int(v) for k, v in (data.get("check_counts") or {}).items()},
                      [i for i in data.get("issues") or [] if isinstance(i, dict)], missed)


def _not_data(resp: JsonResponse) -> str:
    """Say what came back instead of the report, so the cause can be found from the log."""
    parts = [f"The site answered HTTP {resp.status}", resp.error]
    if resp.content_type:
        parts.append(f"type {resp.content_type}")
    if resp.final_url:
        parts.append(f"from {resp.final_url}")
    message = ", ".join(p for p in parts if p) + "."
    if resp.preview:
        message += f" It said: {resp.preview}"
    return message


def fetch_report(site: str, login: tuple[str, str],
                 get_json: Callable[..., JsonResponse]) -> SiteReport:
    resp = get_json(site.rstrip("/") + REPORT_PATH, login=login)
    if resp.blocked:
        raise SiteError("blocked", f"The site's firewall refused the request ({resp.blocked}).")
    if resp.status == 0:
        raise SiteError("unreachable", f"The site couldn't be reached: {resp.error}")
    if resp.status == 401:
        raise SiteError("login", "WordPress rejected the application password (HTTP 401).")
    if resp.status == 403:
        raise SiteError("permission", "That user may not read the report (HTTP 403); it needs an "
                                      "administrator, or a role that can edit others' drugs.")
    if resp.status == 404:
        raise SiteError("plugin", "The report address wasn't found (HTTP 404); MedLookup 1.5.0 or "
                                  "later must be active.")
    if not resp.ok:
        raise SiteError("unreachable", _not_data(resp))
    return parse_report(resp.data)

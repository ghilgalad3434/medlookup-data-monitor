"""The only place this repository imports Rankd Suite code (decision 0013 in the suite).

The suite is found through the RANKD_DIR environment variable, else the rankd-suite folder
next to this repository. Everything borrowed is listed in docs/suite-contract.md, and the same
list must be in the suite's docs/external-repos.md.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from medlookup_monitor import __version__
from medlookup_monitor.http_client import WebRules

TOOL = "MedlookupDataMonitor"     # User-Agent name: the repository name in TitleCase
ISSUE_SOURCE = "medlookup-monitor"
STATE_FOLDER = "medlookup-monitor"


class SuiteNotFoundError(RuntimeError):
    pass


def _suite_dir() -> Path:
    env = os.environ.get("RANKD_DIR")
    candidates = [Path(env)] if env else []
    candidates.append(Path(__file__).resolve().parent.parent / "rankd-suite")
    for path in candidates:
        if (path / "rankd_auth.py").is_file() and (path / "core").is_dir():
            return path
    raise SuiteNotFoundError("Rankd Suite not found: set RANKD_DIR, or keep this repository next to "
                        "rankd-suite in Documents\\GitHub.")


SUITE_DIR = _suite_dir()
if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

# Modules imported by their full names: `from core import notify` gives core's notify()
# function, not the module.
import core.issues as _issues  # noqa: E402
import core.web as _web  # noqa: E402
import rankd_auth  # noqa: E402  (needs the suite on the path first)
from core.notify import notify as _notify  # noqa: E402
from core.profiles import load_profile  # noqa: E402
from core.profiles import state_dir as _state_dir  # noqa: E402
from core.storage import load_json, save_json  # noqa: E402

LOGS_DIR = Path(rankd_auth.LOGS_DIR)


def web_rules() -> WebRules:
    return WebRules(headers=lambda: _web.headers(TOOL, __version__),
                    is_blocked=_web.is_blocked,
                    retry_after_seconds=_web.retry_after_seconds)


def blocked_title(host: str) -> str:
    return _web.blocked_title(TOOL, host)


def blocked_details(host: str, reason: str, url: str = "") -> str:
    return _web.blocked_details(host, reason, url)


def state_dir(cfg: dict) -> Path:
    return Path(_state_dir(cfg, STATE_FOLDER))


def report_issue(key: str, title: str, cfg: dict, severity: str = "notice", site: str = "",
                 details: str = "") -> None:
    _issues.report(key, title, severity=severity, source=ISSUE_SOURCE, site=site, details=details,
                   profile=cfg["_profile"]["name"])


def sweep_issues(seen_keys: set[str], cfg: dict) -> None:
    _issues.sweep(ISSUE_SOURCE, seen_keys, profile=cfg["_profile"]["name"])


def send_report(subject: str, html: str, cfg: dict, to: list[str] | None,
                attachments: list[str], dry_run: bool = False) -> str:
    """The report email: sent now, never held for the morning digest. notify() adds the
    profile's subject prefix ([CHGT] for own sites)."""
    return _notify(subject, html, cfg, html=True, attachments=attachments, to=to,
                          dry_run=dry_run, immediate=True)


__all__ = ["LOGS_DIR", "SUITE_DIR", "SuiteNotFoundError", "blocked_details", "blocked_title",
           "load_json", "load_profile", "report_issue", "save_json", "send_report", "state_dir",
           "sweep_issues", "web_rules"]

"""One monitor run: read the site's report, compare with the FDA and the lists, email the result.

The suite (config, keys, state files, issues, email) comes in as `suite`, which is
suite_bridge in real runs and a fake in the tests.
"""

from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import cms, fda
from .gaps import find_gaps
from .http_client import HttpClient
from .reference import load_lists
from .report_email import FdaFinding, ReportInput, RunNotes, build_html, counts, subject, write_csv
from .site import Drug, SiteError, fetch_report

_log = logging.getLogger("medlookup_monitor")

SETTINGS_KEY = "medlookup_monitor"
DEFAULTS: dict[str, Any] = {
    "site": "https://latammeds.link",
    "report_to": None,          # None: the profile's notification address
    "us_top": 1000,             # how many of the most-prescribed US medicines to compare
    "fda_per_run": 300,         # 3 requests each; openFDA allows 1,000 a day without a key
    "fda_recheck_days": 90,
    "cms_dataset": cms.DATASET,
}
KEEP_REPORTS = 6               # CSV attachments kept in the state folder


def _host(url: str) -> str:
    host = urlsplit(url if "//" in url else f"//{url}").netloc.lower()
    return host[4:] if host.startswith("www.") else host


def settings(cfg: dict) -> dict[str, Any]:
    merged = {**DEFAULTS, **(cfg.get(SETTINGS_KEY) or {})}
    for key in ("us_top", "fda_per_run", "fda_recheck_days"):
        merged[key] = max(0, int(merged[key]))
    if isinstance(merged["report_to"], str):
        merged["report_to"] = [a.strip() for a in merged["report_to"].split(",") if a.strip()]
    return merged


def find_login(cfg: dict, site: str) -> tuple[str, str] | None:
    """The site's WordPress login from the profile's clients (wp_credentials), the same
    place every suite tool keeps them. The password is already filled in from the vault."""
    wanted = _host(site)
    for client in cfg.get("clients") or []:
        for cred in client.get("wp_credentials") or []:
            if isinstance(cred, dict) and _host(str(cred.get("url", ""))) == wanted:
                user, password = str(cred.get("username") or ""), str(cred.get("app_password") or "")
                if user and password and not password.startswith("vault:"):
                    return user, password
    return None


# ── FDA: a share of the drugs each run, results kept ──────────────────────────

def _stale(old: dict | None, drug: Drug) -> bool:
    """A saved FDA result that no longer counts: never checked, renamed since, or checked
    with older matching rules (fda.RULES), which may have missed a listing."""
    return not old or old.get("generic_en") != drug.generic_en or old.get("rules") != fda.RULES


def _due(drugs: list[Drug], saved: dict, today: date, recheck_days: int) -> list[Drug]:
    def priority(drug: Drug) -> tuple:
        old = saved.get(str(drug.id))
        if _stale(old, drug):
            return (0, "")
        return (1, old.get("checked", ""))     # oldest first
    limit = (today - timedelta(days=recheck_days)).isoformat()
    due = [d for d in drugs if d.generic_en and (
        _stale(saved.get(str(d.id)), d) or saved[str(d.id)].get("checked", "") <= limit)]
    return sorted(due, key=priority)


def run_fda(drugs: list[Drug], saved: dict, client: HttpClient, today: date, per_run: int,
            recheck_days: int) -> tuple[dict, int, str]:
    """Check up to per_run drugs. Returns (results by drug id, how many checked now,
    the block reason if the FDA refused us)."""
    done = 0
    for drug in _due(drugs, saved, today, recheck_days)[:per_run]:
        result = fda.check_drug(drug.generic_en, client.get_json)
        if result.blocked:
            return saved, done, result.blocked
        if result.error:
            _log.warning("FDA check skipped for %s: %s", drug.name, result.error)
            continue
        saved[str(drug.id)] = {"generic_en": drug.generic_en, "checked": today.isoformat(),
                               "rules": fda.RULES, "result": result.to_json()}
        done += 1
    ids = {str(d.id) for d in drugs}
    return {k: v for k, v in saved.items() if k in ids}, done, ""


def fda_findings(drugs: list[Drug], saved: dict) -> list[FdaFinding]:
    findings = []
    for drug in drugs:
        old = saved.get(str(drug.id))
        if _stale(old, drug):
            continue          # shown again once it's checked with the current rules
        problems = fda.disagreements(drug.us_status, drug.schedule, fda.FdaResult.from_json(old["result"]))
        if problems:
            findings.append(FdaFinding(drug, problems))
    return sorted(findings, key=lambda f: f.drug.name.lower())


# ── US most prescribed: downloaded about once a month ─────────────────────────

def top_us(cache: dict | None, client: HttpClient, opts: dict, today: date) -> tuple[list, dict | None, str]:
    """Returns (ranked list, cache to save or None, problem text)."""
    fresh = cache and cache.get("dataset") == opts["cms_dataset"] and cache.get("top") == opts["us_top"] \
        and cache.get("fetched", "") >= (today - timedelta(days=cms.CACHE_DAYS)).isoformat()
    if fresh:
        return [cms.TopDrug(**d) for d in cache["drugs"]], None, ""
    try:
        ranked = cms.rank(cms.fetch_rows(client.get_json, opts["cms_dataset"]), opts["us_top"])
    except cms.CmsError as exc:
        if cache and cache.get("drugs"):
            return ([cms.TopDrug(**d) for d in cache["drugs"]], None,
                    f"US most-prescribed list: couldn't refresh it ({exc}); used the copy from "
                    f"{cache.get('fetched')}.")
        return [], None, f"US most-prescribed list: couldn't download it ({exc})."
    new_cache = {"dataset": opts["cms_dataset"], "top": opts["us_top"], "fetched": today.isoformat(),
                 "drugs": [vars(d) for d in ranked]}
    return ranked, new_cache, ""


# ── the run ───────────────────────────────────────────────────────────────────

def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="monitor.py", description="MedLookup data monitor")
    parser.add_argument("--profile", default="own", help="suite profile (default: own)")
    parser.add_argument("--dry-run", action="store_true",
                        help="build the report and save it as preview.html, but don't email it")
    parser.add_argument("--skip-fda", action="store_true", help="don't contact the FDA this run")
    parser.add_argument("--skip-us-top", action="store_true", help="don't use the US most-prescribed list")
    parser.add_argument("--fda-limit", type=int, help="check at most this many drugs with the FDA")
    return parser.parse_args(argv)


def _prune_reports(folder: Path) -> None:
    for old in sorted(folder.glob("medlookup-report-*.csv"))[:-KEEP_REPORTS]:
        try:
            old.unlink()
        except OSError as exc:
            _log.warning("couldn't remove old report %s: %s", old.name, exc)


def run(suite, argv: list[str] | None = None, today: date | None = None) -> int:
    args = parse_args(argv)
    today = today or date.today()
    cfg = suite.load_profile(args.profile)
    opts = settings(cfg)
    host = _host(opts["site"])
    state = Path(suite.state_dir(cfg))
    seen: set[str] = set()

    def problem(key: str, title: str, severity: str = "notice", details: str = "") -> None:
        seen.add(key)
        suite.report_issue(key, title, cfg, severity=severity, site=host, details=details)

    login = find_login(cfg, opts["site"])
    if not login:
        problem(f"medlookup:login:{host}", f"MedLookup monitor: no WordPress login for {host}", "high",
                f"Add {host} with a username and application password (wp_credentials) to the "
                f"{cfg['_profile']['name']} profile's clients, with the password in the Key Vault.")
        suite.sweep_issues(seen, cfg)
        _log.error("no WordPress login for %s; nothing checked", host)
        return 1

    client = HttpClient(suite.web_rules())
    try:
        report = fetch_report(opts["site"], login, client.get_json)
    except SiteError as exc:
        if exc.kind == "blocked":
            problem(f"medlookup:blocked:{host}", suite.blocked_title(host), "high",
                    suite.blocked_details(host, str(exc)))
        else:
            problem(f"medlookup:site:{host}", f"MedLookup monitor couldn't read {host}'s report",
                    "high", str(exc))
        suite.sweep_issues(seen, cfg)
        _log.error("site report failed (%s): %s", exc.kind, exc)
        return 1

    notes = RunNotes()
    lists = load_lists()
    if not lists:
        notes.problems.append("No official lists are imported (data/reference is empty).")

    ranked: list = []
    if not args.skip_us_top and opts["us_top"]:
        cache_path = state / "us_top.json"
        ranked, new_cache, trouble = top_us(suite.load_json(cache_path), client, opts, today)
        if new_cache:
            suite.save_json(cache_path, new_cache)
        if trouble:
            notes.problems.append(trouble)
            if not ranked:
                problem("medlookup:cms", "MedLookup monitor couldn't download the US most-prescribed list",
                        details=trouble)

    fda_path = state / "fda.json"
    saved = suite.load_json(fda_path, {}) or {}
    checked_now = 0
    if not args.skip_fda:
        per_run = opts["fda_per_run"] if args.fda_limit is None else max(0, args.fda_limit)
        saved, checked_now, blocked = run_fda(report.drugs, saved, client, today, per_run,
                                              opts["fda_recheck_days"])
        suite.save_json(fda_path, saved)
        if blocked:
            problem("medlookup:blocked:api.fda.gov", suite.blocked_title("api.fda.gov"),
                    details=suite.blocked_details("api.fda.gov", blocked))
            notes.problems.append(f"The FDA's API refused the requests ({blocked}); "
                                  f"{checked_now} drugs were compared before that.")
    else:
        notes.info.append("FDA comparison skipped this run (--skip-fda); earlier results are shown.")

    gaps = find_gaps(report.all_keys(), lists, ranked, report.missed)
    previous = suite.load_json(state / "last_run.json")
    data = ReportInput(today, report, gaps, lists, fda_findings(report.drugs, saved),
                       sum(1 for d in report.drugs if str(d.id) in saved), checked_now, notes, previous)

    html = build_html(data)
    csv_path = state / f"medlookup-report-{today.isoformat()}.csv"
    write_csv(data, csv_path)
    if args.dry_run:
        (state / "preview.html").write_text(html, encoding="utf-8")
        _log.info("dry run: report saved to %s", state / "preview.html")
    suite.send_report(subject(data), html, cfg, opts["report_to"], [str(csv_path)], dry_run=args.dry_run)
    if not args.dry_run:
        suite.save_json(state / "last_run.json", {"date": today.isoformat(), **counts(data),
                                                  "sent": datetime.now().isoformat(timespec="seconds")})
    _prune_reports(state)
    suite.sweep_issues(seen, cfg)
    _log.info("report %s: %s", "built" if args.dry_run else "sent", subject(data))
    return 0

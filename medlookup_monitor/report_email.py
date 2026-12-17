"""The biweekly report email (HTML) and its CSV attachment.

All wording is here, in one place. Everything that comes from the site or the lists is
escaped before it goes into the HTML.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path

from .gaps import Candidate, GapReport, MissedNote
from .reference import RefList
from .site import DATA_CHECK_PATH, MISSED_PATH, Drug, SiteReport

PURPLE, NAVY, GRAY = "#7C00A0", "#013088", "#555555"
SHOW_GAPS = 25
SHOW_HOSPITAL_GAPS = 10
SHOW_MISSED = 15
SHOW_FDA = 30
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
SEVERITY_LABEL = {"error": "Fix", "warning": "Check", "info": "FYI"}


@dataclass
class FdaFinding:
    drug: Drug
    problems: list[str]


@dataclass
class RunNotes:
    """What couldn't be done this run, and housekeeping lines, for the top of the email."""
    problems: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)


@dataclass
class ReportInput:
    today: date
    site: SiteReport
    gaps: GapReport
    lists: list[RefList]
    fda_findings: list[FdaFinding]
    fda_checked: int              # drugs with a saved FDA result
    fda_this_run: int
    notes: RunNotes
    previous: dict | None = None  # the last run's summary


def long_date(day: date) -> str:
    """"December 17, 2026" (strftime's %-d doesn't exist on Windows)."""
    return f"{day:%B} {day.day}, {day.year}"


def _a(url: str, text: str) -> str:
    return f'<a href="{escape(url, quote=True)}" style="color:{NAVY}">{escape(text)}</a>'


def _h2(text: str) -> str:
    return (f'<h2 style="color:{PURPLE};font-size:17px;margin:26px 0 8px;border-bottom:2px solid '
            f'{PURPLE};padding-bottom:4px">{escape(text)}</h2>')


def _table(headers: list[str], rows: list[list[str]]) -> str:
    """rows hold HTML that is already escaped."""
    th = "".join(f'<th style="text-align:left;padding:5px 8px;background:{NAVY};color:#fff;'
                 f'font-weight:600">{escape(h)}</th>' for h in headers)
    body = "".join(
        "<tr>" + "".join(f'<td style="padding:5px 8px;border-bottom:1px solid #ddd;vertical-align:top">'
                         f"{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<table style="border-collapse:collapse;font-size:14px;width:100%">{th}{body}</table>'


def counts(data: ReportInput) -> dict[str, int]:
    site = data.site
    to_fix = sum(n for t, n in site.check_counts.items()
                 if site.check_types.get(t, {}).get("severity") == "error")
    to_check = sum(n for t, n in site.check_counts.items()
                   if site.check_types.get(t, {}).get("severity") == "warning")
    return {"drugs": len(site.drugs), "to_fix": to_fix, "to_check": to_check,
            "fda": len(data.fda_findings), "gaps_everyday": sum(g.everyday for g in data.gaps.gaps),
            "missed": len(site.missed)}


def subject(data: ReportInput) -> str:
    c = counts(data)
    parts = [f"{c['to_fix']} to fix" if c["to_fix"] else "nothing to fix",
             f"{c['fda']} US status to check" if c["fda"] else "",
             f"{c['gaps_everyday']} medicines to consider adding"]
    return "MedLookup data check: " + ", ".join(p for p in parts if p)


def _summary(data: ReportInput) -> str:
    c = counts(data)
    lines = [
        f"<b>{c['drugs']}</b> drugs in MedLookup {escape(data.site.plugin_version)} on "
        f"{_a(data.site.site, data.site.site.replace('https://', '').rstrip('/'))}.",
        f"<b>{c['to_fix']}</b> problems to fix and <b>{c['to_check']}</b> to check on the site; "
        f"<b>{c['fda']}</b> US statuses that disagree with the FDA.",
        f"<b>{c['missed']}</b> searches that found nothing; <b>{c['gaps_everyday']}</b> everyday "
        "medicines on the official lists that MedLookup doesn't have yet.",
    ]
    prev = data.previous or {}
    if prev.get("date"):
        lines.append(f'<span style="color:{GRAY}">Last report ({escape(prev["date"])}): '
                     f"{prev.get('to_fix', 0)} to fix, {prev.get('fda', 0)} US statuses, "
                     f"{prev.get('gaps_everyday', 0)} medicines to consider.</span>")
    return "".join(f'<p style="margin:4px 0">{line}</p>' for line in lines)


def _notes(notes: RunNotes) -> str:
    out = ""
    if notes.problems:
        items = "".join(f"<li>{escape(p)}</li>" for p in notes.problems)
        out += (f'<div style="background:#fff4e5;border-left:4px solid #c25e00;padding:8px 12px;'
                f'margin:12px 0"><b>Not everything could be checked this time:</b><ul style="margin:6px 0">'
                f"{items}</ul></div>")
    if notes.info:
        out += "".join(f'<p style="color:{GRAY};margin:4px 0">{escape(i)}</p>' for i in notes.info)
    return out


def _site_checks(data: ReportInput) -> str:
    site = data.site
    rows = []
    for type_id, info in sorted(site.check_types.items(),
                                key=lambda kv: SEVERITY_ORDER.get(kv[1].get("severity", "info"), 3)):
        n = site.check_counts.get(type_id, 0)
        if not n:
            continue
        examples = [i.get("title", "") for i in site.issues if i.get("type") == type_id][:3]
        more = f" and {n - len(examples)} more" if n > len(examples) else ""
        rows.append([escape(SEVERITY_LABEL.get(info.get("severity", ""), "")),
                     escape(info.get("label", type_id)), str(n),
                     escape(", ".join(examples)) + escape(more)])
    link = _a(site.site.rstrip("/") + DATA_CHECK_PATH, "Open the Data check page")
    if not rows:
        return _h2("On the site") + f"<p>No problems found. {link}</p>"
    return (_h2("On the site") + _table(["Level", "Problem", "Drugs", "For example"], rows)
            + f'<p style="margin:6px 0">{link} for the full lists with edit links.</p>')


def _fda(data: ReportInput) -> str:
    head = _h2("US status compared with the FDA")
    scope = (f'<p style="color:{GRAY};margin:4px 0">{data.fda_checked} of {len(data.site.drugs)} drugs '
             f"compared so far ({data.fda_this_run} this run; the rest follow in the next runs). "
             "The FDA lists what is sold in the US; it doesn't know state rules such as "
             "behind-the-counter sales.</p>")
    if not data.fda_findings:
        return head + "<p>No disagreements.</p>" + scope
    rows = [[_a(f.drug.edit_url, f.drug.name) if f.drug.edit_url else escape(f.drug.name),
             "<br>".join(escape(p) for p in f.problems)] for f in data.fda_findings[:SHOW_FDA]]
    more = len(data.fda_findings) - SHOW_FDA
    tail = f"<p>…and {more} more in the attached CSV.</p>" if more > 0 else ""
    return head + _table(["Drug", "What differs"], rows) + tail + scope


def _missed_row(note: MissedNote) -> list[str]:
    if note.in_medlookup:
        hint = ("MedLookup has " + _a(note.in_medlookup.edit_url, note.in_medlookup.name)
                + ": add this spelling as a brand or name?")
    elif note.on_lists:
        hint = "Not in MedLookup; on " + escape(", ".join(note.on_lists.sources)) + " lists."
    else:
        hint = "Not on any list: maybe a brand name or a misspelling."
    return [escape(note.search.term), str(note.search.hits), hint]


def _missed(data: ReportInput) -> str:
    head = _h2("Searches that found nothing")
    link = _a(data.site.site.rstrip("/") + MISSED_PATH, "Missed searches page")
    if not data.gaps.missed:
        return head + f"<p>None since the last review. ({link})</p>"
    rows = [_missed_row(n) for n in data.gaps.missed[:SHOW_MISSED]]
    return (head + _table(["Searched for", "Times", "Suggestion"], rows)
            + f'<p style="margin:6px 0">Mark each one Added or Ignore on the {link}.</p>')


def _gap_rows(gaps: list[Candidate], limit: int) -> list[list[str]]:
    return [[escape(g.name), escape(g.spanish_name if g.spanish_name != g.name else ""),
             escape(", ".join(g.sources)), str(g.cms_rank) if g.cms_rank < 10 ** 6 else "",
             str(g.searches) if g.searches else ""] for g in gaps[:limit]]


def _gaps(data: ReportInput) -> str:
    everyday = [g for g in data.gaps.gaps if g.everyday]
    hospital = [g for g in data.gaps.gaps if not g.everyday]
    headers = ["Medicine", "Spanish name", "On lists", "US rank", "Searches"]
    out = _h2("Medicines to consider adding")
    out += (f'<p style="color:{GRAY};margin:4px 0">Everyday medicines first, then the ones people '
            "searched for, then those on more lists. The full list is in the attached CSV.</p>")
    out += _table(headers, _gap_rows(everyday, SHOW_GAPS)) if everyday else "<p>None.</p>"
    if hospital:
        out += (f'<p style="margin:14px 0 4px"><b>Hospital-only</b> (injections, IV, vaccines), '
                f"{len(hospital)} in all; the first {min(len(hospital), SHOW_HOSPITAL_GAPS)}:</p>")
        out += _table(headers, _gap_rows(hospital, SHOW_HOSPITAL_GAPS))
    if data.gaps.combos_from_parts:
        out += (f'<p style="margin:10px 0">{len(data.gaps.combos_from_parts)} combinations are '
                "missing whose ingredients MedLookup already has on their own (in the CSV).</p>")
    return out


def _coverage(data: ReportInput) -> str:
    rows = []
    for c in data.gaps.coverage:
        pct = round(100 * c.everyday_covered / c.everyday_total) if c.everyday_total else 0
        rows.append([escape(c.title), f"{c.covered} of {c.total}",
                     f"{c.everyday_covered} of {c.everyday_total} ({pct}%)"])
    editions = []
    for ref in data.lists:
        stale = (f' <b style="color:#c25e00">Older than its usual {ref.info.update_months}-month cycle: '
                 f"check for a new edition at {_a(ref.info.url, ref.info.url)}</b>"
                 if ref.is_stale(data.today) else "")
        editions.append(f"<li>{escape(ref.info.title)} ({escape(ref.info.country)}): "
                        f"{escape(ref.edition)}, published {ref.published.isoformat()}.{stale}</li>")
    return (_h2("How much of each list MedLookup covers")
            + _table(["List", "All medicines", "Everyday medicines"], rows)
            + f'<ul style="color:{GRAY};font-size:13px">{"".join(editions)}</ul>')


def build_html(data: ReportInput) -> str:
    body = "".join([
        f'<h1 style="color:{NAVY};font-size:21px;margin:0 0 10px">MedLookup data check, '
        f"{long_date(data.today)}</h1>",
        _summary(data), _notes(data.notes), _site_checks(data), _fda(data), _missed(data),
        _gaps(data), _coverage(data),
        f'<p style="color:{GRAY};font-size:12px;margin-top:24px">Sent every two weeks by '
        "medlookup-data-monitor. Nothing on the site was changed.</p>",
    ])
    return (f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:0 auto;'
            f'color:#222;line-height:1.45">{body}</div>')


CSV_FIELDS = ("kind", "medicine", "spanish_name", "on_lists", "everyday", "us_rank", "searches",
              "detail", "edit_link")


def write_csv(data: ReportInput, path: Path) -> None:
    """Everything in one file: FDA differences, missed searches and all gaps."""
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:   # BOM: Excel reads UTF-8
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for f in data.fda_findings:
            writer.writerow({"kind": "US status vs FDA", "medicine": _safe(f.drug.name),
                             "detail": _safe(" ".join(f.problems)), "edit_link": f.drug.edit_url})
        for note in data.gaps.missed:
            writer.writerow({"kind": "Search with no results", "medicine": _safe(note.search.term),
                             "searches": note.search.hits,
                             "detail": _safe(f"MedLookup has {note.in_medlookup.name}" if note.in_medlookup
                                             else ", ".join(note.on_lists.sources) if note.on_lists else ""),
                             "edit_link": note.in_medlookup.edit_url if note.in_medlookup else ""})
        for kind, rows in (("Missing medicine", data.gaps.gaps),
                           ("Missing combination", data.gaps.combos_from_parts)):
            for g in rows:
                writer.writerow({"kind": kind, "medicine": _safe(g.name),
                                 "spanish_name": _safe(g.spanish_name),
                                 "on_lists": ", ".join(g.sources), "everyday": "yes" if g.everyday else "no",
                                 "us_rank": g.cms_rank if g.cms_rank < 10 ** 6 else "",
                                 "searches": g.searches or ""})


def _safe(text: str) -> str:
    """Keep a spreadsheet from reading a cell as a formula (a search term is visitor input)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text

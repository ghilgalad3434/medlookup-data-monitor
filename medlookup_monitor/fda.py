"""Compare MedLookup's US status and schedule with the FDA's drug listings (openFDA NDC).

For each drug, three small "count" requests:
  1. which exact generic names the FDA uses for it ("Acetaminophen and Codeine Phosphate"),
     keeping only names that are the same medicine (not a bigger combination that includes it);
  2. how many of those listings are OTC and how many prescription;
  3. their DEA schedules.

The FDA directory lists products currently marketed in the US. It answers "is this sold OTC,
by prescription, or not at all, and is it controlled?", which is what MedLookup's US badge says.
It doesn't know about state rules (behind-the-counter sales), so those count as OTC here.

Without an openFDA API key the limit is 1,000 requests a day, so each run checks a share of
the drugs (the ones never checked, then the ones checked longest ago) and keeps the results.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from urllib.parse import quote

from .http_client import JsonResponse
from .names import ACID_WORDS, COMBO_SPLIT, FILLER_WORDS, SALT_WORDS, name_keys, part_key, strip_accents

API = "https://api.fda.gov/drug/ndc.json"
MAX_EXACT_NAMES = 15           # keeps the address short
MINOR_SHARE = 0.05             # a side with fewer listings than this share is ignored...
MINOR_COUNT = 2                # ...and so is one with this many or fewer

OTC_TYPE = "HUMAN OTC DRUG"
RX_TYPE = "HUMAN PRESCRIPTION DRUG"
DEA_TO_SCHEDULE = {"CII": "Schedule II", "CIII": "Schedule III", "CIV": "Schedule IV",
                   "CV": "Schedule V", "CI": "Schedule I"}
NOT_SOLD = ("Not available in the US", "Withdrawn from US market")


@dataclass
class FdaResult:
    """What the FDA says about one drug. error is set when it couldn't be checked."""
    otc: int = 0
    rx: int = 0
    schedule: str = ""
    names: list[str] = field(default_factory=list)
    error: str = ""
    blocked: str = ""

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> FdaResult:
        return cls(**{k: data.get(k, v) for k, v in asdict(cls()).items()})


def _term(text: str) -> str:
    return quote(text, safe="")


# Raise when the matching changes in a way that could find listings an earlier check missed:
# saved results with another number are checked again at the next run.
RULES = 2
MAX_SEARCHES = 3              # different spellings tried before "no US listing"


def _searches(generic_en: str) -> list[str]:
    """generic_name:(acetaminophen+AND+codeine) for 'acetaminophen/codeine'.

    Parts that are the same medicine ("acetaminophen / paracetamol") are one ingredient, not
    a combination, so each spelling becomes its own search, tried in turn: the FDA uses the
    US name, which may not be the first one written."""
    spellings: dict[str, list[list[str]]] = {}
    for part in COMBO_SPLIT.split(strip_accents(generic_en)):
        key = part_key(part)
        found = re.findall(r"[a-z]{3,}", part)
        words = [w for w in found if w not in SALT_WORDS and w not in FILLER_WORDS and w not in ACID_WORDS]
        words = words or [w for w in found if w not in FILLER_WORDS]   # "sodium chloride"
        if key and words:
            spellings.setdefault(key, []).append(words)
    searches = [[]]
    for options in spellings.values():
        searches = [s + o for s in searches for o in options]
    return ["generic_name:(" + "+AND+".join(_term(w) for w in words) + ")"
            for words in searches[:MAX_SEARCHES] if words]


def _counts(resp: JsonResponse) -> dict[str, int]:
    """{term: count} from a count request; empty when the FDA found nothing (404)."""
    if resp.status == 404:
        return {}
    return {str(r.get("term", "")): int(r.get("count", 0)) for r in (resp.data or {}).get("results", [])}


def _failed(resp: JsonResponse) -> FdaResult | None:
    if resp.blocked:
        return FdaResult(blocked=resp.blocked, error=f"blocked ({resp.blocked})")
    if resp.status == 404:
        return None
    if not resp.ok:
        return FdaResult(error=resp.error or f"HTTP {resp.status}")
    return None


def check_drug(generic_en: str, get_json: Callable[[str], JsonResponse]) -> FdaResult:
    searches = _searches(generic_en)
    if not searches:
        return FdaResult(error="no English generic name to search for")
    wanted = name_keys(generic_en, whole_aliases=False)

    names: list[str] = []
    for search in searches:
        resp = get_json(f"{API}?search={search}&count=generic_name.exact&limit=100")
        failed = _failed(resp)
        if failed:
            return failed
        names = [n for n in _counts(resp) if name_keys(n, whole_aliases=False) & wanted][:MAX_EXACT_NAMES]
        if names:
            break
    if not names:
        return FdaResult()        # no US listing for this medicine

    exact = "generic_name.exact:(" + "+".join(_term(f'"{n}"') for n in names) + ")"
    types = get_json(f"{API}?search={exact}&count=product_type.exact")
    failed = _failed(types)
    if failed:
        return failed
    schedules = get_json(f"{API}?search={exact}&count=dea_schedule")
    failed = _failed(schedules)
    if failed:
        return failed

    type_counts = _counts(types)
    dea = _counts(schedules)
    top_schedule = max(dea, key=lambda t: dea[t]) if dea else ""
    return FdaResult(otc=type_counts.get(OTC_TYPE, 0), rx=type_counts.get(RX_TYPE, 0),
                     schedule=DEA_TO_SCHEDULE.get(top_schedule, top_schedule), names=names)


def _counts_as(side: int, total: int) -> bool:
    return side > MINOR_COUNT and side >= MINOR_SHARE * total


def disagreements(us_status: str, schedule: str, result: FdaResult) -> list[str]:
    """Plain-language differences between MedLookup and the FDA. Empty when they agree, or
    when the drug couldn't be checked (that's reported separately)."""
    if result.error:
        return []
    total = result.otc + result.rx
    otc, rx = _counts_as(result.otc, total), _counts_as(result.rx, total)
    status = us_status.strip()
    listed = f"FDA lists {result.otc} OTC and {result.rx} prescription products"
    problems = []

    if not otc and not rx:
        if status and status not in NOT_SOLD:
            problems.append(f'MedLookup says "{status}", but the FDA has no current US listing for it.')
    elif status in NOT_SOLD:
        problems.append(f'MedLookup says "{status}", but the {listed}.')
    elif otc and rx:
        if status != "OTC and Rx (dose-dependent)":
            problems.append(f'MedLookup says "{status or "(empty)"}"; the {listed}, which usually '
                            'means "OTC and Rx (dose-dependent)".')
    elif otc:
        if status not in ("OTC", "OTC (behind counter)"):
            problems.append(f'MedLookup says "{status or "(empty)"}"; the {listed} (OTC only).')
    elif status not in ("Rx only", "Schedule II", "Schedule III", "Schedule IV", "Schedule V"):
        problems.append(f'MedLookup says "{status or "(empty)"}"; the {listed} (prescription only).')

    ours = (schedule or (status if status.startswith("Schedule") else "")).strip()
    if result.schedule and result.schedule != ours:
        problems.append(f'The FDA listings are mostly {result.schedule}; MedLookup has '
                        f'{ours or "no schedule"}.')
    elif ours and not result.schedule and (otc or rx):
        problems.append(f"MedLookup has {ours}; none of the FDA listings carry a DEA schedule.")
    return problems

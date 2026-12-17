"""The most-prescribed medicines in the US, from CMS's Medicare Part D Spending by Drug data.

Each row is one brand (or "Overall" for all makers of it) with its total claims per year.
The monitor sums claims per generic medicine for the latest year in the data and keeps the
top N. Medicare covers mostly people 65 and over, so the list leans toward medicines for older
adults; it is still the broadest free, ranked US list (decided Dec 2026).

The data changes once a year, so the ranked list is saved and only downloaded again when it
is more than CACHE_DAYS old.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .http_client import JsonResponse
from .names import name_keys

DATASET = "7e0b4365-fd63-4a29-8f5e-e0ac9f66a81b"   # Medicare Part D Spending by Drug
API = "https://data.cms.gov/data-api/v1/dataset/{dataset}/data"
PAGE_SIZE = 5000
MAX_PAGES = 20
CACHE_DAYS = 30
CLAIMS_FIELD = re.compile(r"^Tot_Clms_(\d{4})$")
# Supplies, not medicines.
NOT_MEDICINES = re.compile(r"\bneedles?\b|syringe|test strips?|\blancets?\b|supplies|glucose blood|"
                           r"blood sugar diagnostic|alcohol pad", re.IGNORECASE)


@dataclass
class TopDrug:
    rank: int
    name: str          # the generic name as CMS writes it
    claims: int
    year: int


class CmsError(RuntimeError):
    pass


def _latest_year(row: dict) -> int | None:
    years = [int(m.group(1)) for k in row for m in [CLAIMS_FIELD.match(k)] if m]
    return max(years) if years else None


def _claims(value) -> int:
    try:
        return int(float(str(value).replace(",", "")))
    except ValueError:
        return 0


def fetch_rows(get_json: Callable[[str], JsonResponse], dataset: str = DATASET) -> list[dict]:
    rows: list[dict] = []
    base = API.format(dataset=dataset)
    for page in range(MAX_PAGES):
        resp = get_json(f"{base}?size={PAGE_SIZE}&offset={page * PAGE_SIZE}")
        if resp.blocked:
            raise CmsError(f"data.cms.gov refused the request ({resp.blocked})")
        if not resp.ok or not isinstance(resp.data, list):
            raise CmsError(resp.error or f"data.cms.gov answered HTTP {resp.status}")
        rows.extend(resp.data)
        if len(resp.data) < PAGE_SIZE:
            return rows
    raise CmsError(f"more than {MAX_PAGES * PAGE_SIZE} rows; the dataset may have changed shape")


def rank(rows: list[dict], top: int) -> list[TopDrug]:
    """Top medicines by claims in the latest year. Brands of the same medicine (and the
    same medicine under slightly different names) are added together."""
    overall = [r for r in rows if str(r.get("Mftr_Name", "")).strip().lower() == "overall"]
    if not overall:
        raise CmsError("no 'Overall' rows; the dataset may have changed shape")
    year = max(filter(None, (_latest_year(r) for r in overall[:50])), default=None)
    if year is None:
        raise CmsError("no Tot_Clms_<year> column found")
    field = f"Tot_Clms_{year}"

    totals: dict[tuple[str, ...], list] = {}   # key -> [name, claims]
    for row in overall:
        name = " ".join(str(row.get("Gnrc_Name", "")).split())
        claims = _claims(row.get(field, 0))
        if not name or not claims or NOT_MEDICINES.search(name):
            continue
        keys = name_keys(name, whole_aliases=False)
        if not keys:
            continue
        key = min(keys)
        if key in totals:
            totals[key][1] += claims
        else:
            totals[key] = [name, claims]
    ranked = sorted(totals.values(), key=lambda t: (-t[1], t[0].lower()))[:top]
    return [TopDrug(i + 1, name, claims, year) for i, (name, claims) in enumerate(ranked)]

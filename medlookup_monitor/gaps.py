"""Which medicines are on the official lists (or searched for) but not in MedLookup.

The same medicine appears on several lists under different names (Paracetamol / Paracetamol
(acetaminofén) / Acetaminophen), so entries are first merged by their name keys. A merged
medicine is a gap when none of its keys matches a MedLookup drug.

Gaps are ranked for adding:
  1. everyday medicines (taken at home) before hospital-only ones;
  2. medicines people searched for on the site and didn't find;
  3. medicines on more lists;
  4. higher on the US most-prescribed list.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .cms import TopDrug
from .names import name_keys
from .reference import RefList, entry_keys
from .site import Drug, MissedSearch

SOURCE_LABELS = {"who": "WHO", "cnis": "Mexico", "igss": "Guatemala", "cms": "US top"}
NO_RANK = 10 ** 6


@dataclass
class Candidate:
    keys: set[tuple[str, ...]] = field(default_factory=set)
    names: dict[str, str] = field(default_factory=dict)      # source -> name on that list
    everyday: bool = False
    cms_rank: int = NO_RANK
    searches: int = 0                                        # failed searches that match

    @property
    def name(self) -> str:
        """English name when a list has one, else the Spanish one."""
        for source in ("who", "cms", "igss", "cnis"):
            if source in self.names:
                return self.names[source]
        return next(iter(self.names.values()), "")

    @property
    def spanish_name(self) -> str:
        return self.names.get("igss") or self.names.get("cnis") or ""

    @property
    def sources(self) -> list[str]:
        return [SOURCE_LABELS[s] for s in SOURCE_LABELS if s in self.names]

    def sort_key(self) -> tuple:
        return (not self.everyday, -self.searches, -len(self.names), self.cms_rank, self.name.lower())


@dataclass
class ListCoverage:
    list_id: str
    title: str
    total: int
    covered: int
    everyday_total: int
    everyday_covered: int


@dataclass
class MissedNote:
    search: MissedSearch
    in_medlookup: Drug | None = None        # found under another spelling: add it as a brand/name?
    on_lists: Candidate | None = None       # a known medicine MedLookup doesn't have


@dataclass
class GapReport:
    gaps: list[Candidate]
    combos_from_parts: list[Candidate]      # every ingredient is in MedLookup, the combination isn't
    coverage: list[ListCoverage]
    missed: list[MissedNote]


class _Merger:
    def __init__(self) -> None:
        self.candidates: list[Candidate] = []
        self._by_key: dict[tuple[str, ...], Candidate] = {}

    def add(self, source: str, name: str, keys: set[tuple[str, ...]], everyday: bool,
            cms_rank: int = NO_RANK) -> Candidate | None:
        if not keys:
            return None
        found = next((self._by_key[k] for k in keys if k in self._by_key), None)
        if found is None:
            found = Candidate()
            self.candidates.append(found)
        found.keys |= keys
        found.names.setdefault(source, name)
        found.everyday = found.everyday or everyday
        found.cms_rank = min(found.cms_rank, cms_rank)
        for key in keys:
            self._by_key.setdefault(key, found)
        return found

    def find(self, keys: set[tuple[str, ...]]) -> Candidate | None:
        return next((self._by_key[k] for k in keys if k in self._by_key), None)


def _single_parts(site_keys: dict[tuple[str, ...], Drug]) -> set[str]:
    return {key[0] for key in site_keys if len(key) == 1}


def find_gaps(site_keys: dict[tuple[str, ...], Drug], lists: list[RefList],
              top_us: list[TopDrug] | None, missed: list[MissedSearch]) -> GapReport:
    merger = _Merger()
    coverage = []
    for ref in lists:
        covered = everyday_total = everyday_covered = 0
        for entry in ref.entries:
            keys = entry_keys(entry)
            have = bool(keys & site_keys.keys())
            covered += have
            everyday_total += entry.outpatient
            everyday_covered += have and entry.outpatient
            merger.add(ref.list_id, entry.name, keys, entry.outpatient)
        coverage.append(ListCoverage(ref.list_id, ref.info.title, len(ref.entries), covered,
                                     everyday_total, everyday_covered))
    if top_us:
        covered = 0
        for drug in top_us:
            keys = name_keys(drug.name, whole_aliases=False)
            covered += bool(keys & site_keys.keys())
            # Part D pays for medicines picked up at a pharmacy, so all count as everyday.
            merger.add("cms", drug.name, keys, True, drug.rank)
        coverage.append(ListCoverage("cms", f"US most prescribed (Medicare Part D {top_us[0].year}, "
                                     f"top {len(top_us)})", len(top_us), covered, len(top_us), covered))

    notes = []
    for search in missed:
        keys = name_keys(search.term, whole_aliases=False)
        note = MissedNote(search)
        note.in_medlookup = next((site_keys[k] for k in keys if k in site_keys), None)
        if note.in_medlookup is None:
            note.on_lists = merger.find(keys)
            if note.on_lists is not None:
                note.on_lists.searches += search.hits
        notes.append(note)

    parts_in_site = _single_parts(site_keys)
    gaps, combos = [], []
    for candidate in merger.candidates:
        if candidate.keys & site_keys.keys():
            continue
        if any(len(k) > 1 and set(k) <= parts_in_site for k in candidate.keys):
            combos.append(candidate)
        else:
            gaps.append(candidate)
    gaps.sort(key=Candidate.sort_key)
    combos.sort(key=Candidate.sort_key)
    return GapReport(gaps, combos, coverage, notes)

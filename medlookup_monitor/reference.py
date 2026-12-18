"""The official medicine lists kept in data/reference/, and how current they are.

Each list is a CSV (written by import_lists.py) plus an entry in sources.json saying which
edition it is and when it was published. The monitor warns when a list is older than its
usual update cycle, so a new edition doesn't go unnoticed.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .lists_import import ListEntry, write_csv
from .names import name_keys

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "reference"
SOURCES_FILE = DATA_DIR / "sources.json"
MINIMUM_ENTRIES = 100   # fewer than this means the wrong file or a broken import


@dataclass(frozen=True)
class ListInfo:
    title: str
    country: str
    url: str
    update_months: int       # how often a new edition usually appears
    note: str = ""


LISTS: dict[str, ListInfo] = {
    "who": ListInfo("WHO Model List of Essential Medicines", "Global",
                    "https://list.essentialmeds.org/", 24,
                    "New edition every two years (odd years)."),
    "cnis": ListInfo("Compendio Nacional de Insumos para la Salud", "Mexico",
                     "https://www.dof.gob.mx/", 24,
                     "Full edition every two years, by April 30; updates in the DOF in between."),
    "igss": ListInfo("IGSS Listado Básico de Medicamentos", "Guatemala",
                     "https://www.igssgt.org/", 12,
                     "Guatemala has no national essential medicines list; IGSS's is the closest."),
}


@dataclass
class RefList:
    list_id: str
    info: ListInfo
    edition: str
    published: date
    imported: date
    entries: list[ListEntry]

    def age_months(self, today: date) -> int:
        return (today.year - self.published.year) * 12 + today.month - self.published.month

    def is_stale(self, today: date) -> bool:
        return self.age_months(today) > self.info.update_months


def _read_sources() -> dict:
    if not SOURCES_FILE.exists():
        return {}
    with open(SOURCES_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def save_list(list_id: str, entries: list[ListEntry], edition: str, published: str,
              source_file: str, today: date | None = None) -> None:
    if list_id not in LISTS:
        raise ValueError(f"Unknown list {list_id!r}")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(entries, DATA_DIR / f"{list_id}.csv")
    sources = _read_sources()
    sources[list_id] = {"edition": edition, "published": published, "source_file": source_file,
                        "imported": (today or date.today()).isoformat(), "medicines": len(entries)}
    with open(SOURCES_FILE, "w", encoding="utf-8") as fh:
        json.dump(dict(sorted(sources.items())), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def load_lists(data_dir: Path | None = None) -> list[RefList]:
    """Every imported list. A list named in sources.json without its CSV is an error:
    the repository is incomplete, and quietly skipping it would hide gaps."""
    folder = data_dir or DATA_DIR
    sources_path = folder / "sources.json"
    if not sources_path.exists():
        return []
    with open(sources_path, encoding="utf-8") as fh:
        sources = json.load(fh)
    result = []
    for list_id, meta in sources.items():
        if list_id not in LISTS:
            continue
        with open(folder / f"{list_id}.csv", newline="", encoding="utf-8") as fh:
            entries = [ListEntry(r["name"], r["group"], set(filter(None, r["forms"].split("; "))),
                                 r["outpatient"] == "1") for r in csv.DictReader(fh)]
        result.append(RefList(list_id, LISTS[list_id], meta["edition"],
                              date.fromisoformat(meta["published"]),
                              date.fromisoformat(meta["imported"]), entries))
    return result


def entry_keys(entry: ListEntry) -> set[tuple[str, ...]]:
    return name_keys(entry.name, whole_aliases=True)

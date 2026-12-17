"""Import an official medicine list into data/reference/.

Run once each time a list has a new edition (the monitor's email says when one is due):

    python import_lists.py who  eml_export.xlsx  --edition "24th EML (2025)" --published 2025-09-05
    python import_lists.py cnis SALUD_260425.pdf --edition "CNIS 2025"       --published 2025-04-26
    python import_lists.py igss Listado-Basico.pdf --edition "Marzo 2026"    --published 2026-03-01

It rewrites the list's CSV and its entry in data/reference/sources.json, and prints a short
summary. Review the change with `git diff --stat` and commit it like any other change.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from medlookup_monitor import lists_import, reference

READERS = {
    "who": lambda path: lists_import.read_who(path),
    "cnis": lambda path: lists_import.parse_cnis(lists_import.read_pdf_text(path)),
    "igss": lambda path: lists_import.parse_igss(lists_import.read_pdf_text(path)),
}


def _iso_date(text: str) -> str:
    return date.fromisoformat(text).isoformat()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("list", choices=sorted(READERS), help="which list the file is")
    parser.add_argument("file", type=Path, help="the downloaded Excel or PDF file")
    parser.add_argument("--edition", required=True,
                        help='the edition, as the list names it, e.g. "CNIS 2025"')
    parser.add_argument("--published", required=True, type=_iso_date, help="publication date, YYYY-MM-DD")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    try:
        entries = READERS[args.list](args.file)
    except ValueError as exc:   # wrong file for this list
        print(f"Couldn't read {args.file.name}: {exc}", file=sys.stderr)
        return 1
    if len(entries) < reference.MINIMUM_ENTRIES:
        print(f"Only {len(entries)} medicines found in {args.file.name}; that's too few, so nothing "
              "was changed. Is it the right file?", file=sys.stderr)
        return 1

    reference.save_list(args.list, entries, edition=args.edition, published=args.published,
                        source_file=args.file.name)
    everyday = sum(e.outpatient for e in entries)
    print(f"{args.list}: {len(entries)} medicines ({everyday} everyday) from {args.file.name}, "
          f"edition {args.edition}, published {args.published}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

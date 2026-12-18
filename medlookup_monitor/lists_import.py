"""Turn the official medicine lists into the small CSV files the monitor reads.

The source files (a WHO Excel export and two government PDFs) are big and change only every
year or two, so they are read once, here, and the result is kept in data/reference/:

    python import_lists.py who   <eml_export.xlsx>
    python import_lists.py cnis  <SALUD_260425.pdf>   --edition "2025" --published 2025-04-26
    python import_lists.py igss  <Listado-Basico.pdf> --edition "March 2026" --published 2026-03-01

Each CSV has one row per medicine: its name as the list writes it, the list's group or
section, the forms it comes in, and whether it is an everyday (outpatient) medicine, meaning
something taken at home (tablets, syrups, creams, inhalers, eye drops) rather than only given
in a hospital (injections, IV fluids, vaccines, nutrition formulas). The monitor puts
everyday medicines first when it suggests what to add.

The parsers take plain rows or text so the tests can feed them small samples; reading the
real files (openpyxl, pypdf) happens only in the read_* functions.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .names import display, strip_accents

CSV_FIELDS = ("name", "group", "forms", "outpatient")


@dataclass
class ListEntry:
    name: str
    group: str = ""
    forms: set[str] = field(default_factory=set)
    outpatient: bool = False

    def row(self) -> dict[str, str]:
        return {"name": self.name, "group": self.group, "forms": "; ".join(sorted(self.forms)),
                "outpatient": "1" if self.outpatient else "0"}


def _merge(entries: dict[str, ListEntry], name: str, group: str, forms: set[str],
           outpatient: bool) -> None:
    """One row per medicine: a name listed several times (one row per strength) is merged."""
    key = " ".join(name.lower().split())
    entry = entries.get(key)
    if entry is None:
        entries[key] = ListEntry(display(name), group, set(forms), outpatient)
        return
    entry.forms |= forms
    entry.outpatient = entry.outpatient or outpatient
    if group and group not in entry.group.split(" | "):
        entry.group = f"{entry.group} | {group}" if entry.group else group


def write_csv(entries: list[ListEntry], path: Path) -> None:
    rows = sorted(entries, key=lambda e: e.name.lower())
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(e.row() for e in rows)


# ── WHO Model List of Essential Medicines (eEML Excel export) ─────────────────

WHO_HEADER = ("Medicine name", "EML section", "Formulations")
WHO_EVERYDAY_ROUTES = ("oral", "local", "respiratory")
WHO_NOT_EVERYDAY_SECTIONS = ("vaccines", "immunologicals", "covid-19", "blood products",
                             "plasma", "diagnostic agents", "dialysis", "parenteral nutrition")


def parse_who(rows: list[tuple]) -> list[ListEntry]:
    """Rows from the eEML export: header first. Only medicines currently on the list
    (Status "Added"); "Removed" rows are history."""
    if not rows:
        return []
    header = [str(h or "").strip() for h in rows[0]]
    missing = [h for h in (*WHO_HEADER, "Status") if h not in header]
    if missing:
        raise ValueError(f"This doesn't look like the WHO eEML export (missing columns: {missing})")
    col = {h: header.index(h) for h in (*WHO_HEADER, "Status")}
    entries: dict[str, ListEntry] = {}
    for row in rows[1:]:
        name = str(row[col["Medicine name"]] or "").strip()
        if not name or str(row[col["Status"]] or "").strip().lower() != "added":
            continue
        section = str(row[col["EML section"]] or "").strip()
        routes = {line.split(">")[0].strip() for line in str(row[col["Formulations"]] or "").splitlines()
                  if ">" in line}
        everyday = (any(r.lower() in WHO_EVERYDAY_ROUTES for r in routes)
                    and not any(s in section.lower() for s in WHO_NOT_EVERYDAY_SECTIONS))
        _merge(entries, name, section.split(">")[0].strip(), routes, everyday)
    return list(entries.values())


def read_who(path: Path) -> list[ListEntry]:
    import openpyxl  # only needed for importing

    workbook = openpyxl.load_workbook(path, read_only=True)
    try:
        return parse_who(list(workbook.worksheets[0].iter_rows(values_only=True)))
    finally:
        workbook.close()


# ── Mexico: Compendio Nacional de Insumos para la Salud (DOF PDF) ─────────────

CNIS_START = re.compile(r"Categor[ií]a I\.\s*Medicamentos")
CNIS_END = re.compile(r"Categor[ií]a II\.")
CNIS_GROUP = re.compile(r"^Grupo N[º°o]\s*(\d+):\s*(.+)$")
# Groups that are hospital-only by nature: IV solutions and vaccines.
CNIS_NOT_EVERYDAY_GROUPS = ("soluciones electrol", "vacunas")
CNIS_FORMS = (
    "TABLETA", "CÁPSULA", "COMPRIMIDO", "GRAGEA", "JARABE", "ELÍXIR", "SUSPENSIÓN", "SOLUCIÓN",
    "POLVO", "GRANULADO", "CREMA", "UNGÜENTO", "POMADA", "GEL", "LOCIÓN", "ÓVULO", "SUPOSITORIO",
    "GOTAS", "AEROSOL", "PARCHE", "EMULSIÓN", "CHAMPÚ", "IMPLANTE", "ESPUMA", "PASTA", "PERLA",
    "INYECTABLE", "PLUMA", "JERINGA",
)
_CNIS_FORMS_PLAIN = tuple(strip_accents(f).upper() for f in CNIS_FORMS)   # "SOLUCION" too
# A form counts as everyday unless it's an injection or infusion.
CNIS_HOSPITAL_WORDS = ("INYECTABLE", "INFUSIÓN", "PERFUSIÓN", "PARENTERAL", "INTRAVENOSA",
                       "JERINGA", "IMPLANTE", "IRRIGACIÓN", "DIÁLISIS")


# Tags after a medicine's name: the WHO AWaRe antibiotic group, or "(Continúa)" when a page
# break repeats the heading.
CNIS_TAG = re.compile(r"\s*\((?:acceso|vigilancia|reserva|contin[uú]a)\)\s*$", re.IGNORECASE)


def _cnis_name(line: str) -> str:
    """'ROCURONIO, BROMURO DE' -> 'BROMURO DE ROCURONIO'; 'TRAMADOL-PARACETAMOL' ->
    'TRAMADOL / PARACETAMOL' (a dash between two words is a combination in this list)."""
    name = " ".join(CNIS_TAG.sub("", line).split())
    inverted = re.fullmatch(r"([^,]+),\s*(.+?)\s+DE", name)
    if inverted:
        name = f"{inverted.group(2)} DE {inverted.group(1)}"
    name = re.sub(r"\s+DE$", "", name)
    name = re.sub(r"(?<=[A-ZÁÉÍÓÚÑ]{4})\s*[-–]\s*(?=[A-ZÁÉÍÓÚÑ]{4})", " / ", name)
    return name.capitalize()


def _is_heading(line: str) -> bool:
    text = CNIS_TAG.sub("", line.strip())
    return bool(text) and text == text.upper() and bool(re.search(r"[A-ZÁÉÍÓÚÑ]{3}", text)) \
        and not text.startswith(("CADA", "ENVASE", "CAJA"))


def parse_cnis(text: str) -> list[ListEntry]:
    """The CNIS text (pypdf layout mode). A medicine is an all-capitals line followed by the
    'Clave  Descripción ...' table header; its forms are the capitalized form words in the
    lines up to the next medicine."""
    start = CNIS_START.search(text)
    if not start:
        raise ValueError("This doesn't look like the CNIS: 'Categoría I. Medicamentos' not found")
    end = CNIS_END.search(text, start.end())
    lines = text[start.end():end.start() if end else len(text)].splitlines()

    entries: dict[str, ListEntry] = {}
    group = ""
    current: tuple[str, str] | None = None
    forms: set[str] = set()

    def finish() -> None:
        if current:
            name, grp = current
            plain = [strip_accents(f).upper() for f in forms]
            # No form found (an unusual layout): assume everyday rather than hide it.
            takeable = not plain or any(
                not any(strip_accents(h).upper() in f for h in CNIS_HOSPITAL_WORDS) for f in plain)
            everyday = takeable and not any(g in grp.lower() for g in CNIS_NOT_EVERYDAY_GROUPS)
            _merge(entries, name, grp, {f.capitalize() for f in forms}, everyday)

    for i, line in enumerate(lines):
        text_line = line.strip()
        group_match = CNIS_GROUP.match(text_line)
        if group_match:
            group = group_match.group(2).strip()
            continue
        if _is_heading(line):
            following = [x.strip() for x in lines[i + 1:i + 4] if x.strip()]
            # The table header sometimes breaks "Descripción" onto another line.
            if following and following[0].startswith("Clave"):
                finish()
                current, forms = (_cnis_name(text_line), group), set()
                continue
        # A capitalized form, such as "TABLETA" or "SOLUCIÓN INYECTABLE", starts the
        # description column; other columns may share the line.
        first = re.split(r"\s{3,}", text_line)[0]
        if current and first == first.upper() and len(first) < 60 \
                and strip_accents(first).upper().startswith(_CNIS_FORMS_PLAIN):
            forms.add(" ".join(first.split()))
    finish()
    return list(entries.values())


def read_pdf_text(path: Path) -> str:
    from pypdf import PdfReader  # only needed for importing

    reader = PdfReader(str(path))
    out = io.StringIO()
    for page in reader.pages:
        out.write(page.extract_text(extraction_mode="layout") or "")
        out.write("\n")
    return out.getvalue()


# ── Guatemala: IGSS Listado Básico de Medicamentos (PDF table) ────────────────

IGSS_ROW = re.compile(r"^\s*(I{1,3}|IV)\s+\d{1,8}\s")
IGSS_SECTION = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)\.?\s+([A-ZÁÉÍÓÚÑ].+)$")
# Columns are separated by wide gaps; a name can contain a double space ("Lidocaína  clorhidrato").
IGSS_GAP = re.compile(r"\S+(?:\s{1,3}\S+)*")
IGSS_EVERYDAY_ROUTES = ("po", "inhalación", "inhalacion", "inhalado", "inhalación oral", "rectal",
                        "transdérmico", "transdermico", "nasal", "oral o enteral")
# Sections that are hospital-only by nature: vaccines and IV solutions.
IGSS_NOT_EVERYDAY_SECTIONS = ("17.2", "23")
# Section 27 is infant and nutrition formulas, not medicines; it isn't imported.
IGSS_SKIPPED_SECTIONS = ("27",)
NAME_COLUMN_SLACK = 6


def _segments(line: str) -> list[tuple[int, str]]:
    return [(m.start(), m.group()) for m in IGSS_GAP.finditer(line)]


def _igss_everyday(route: str, section: str) -> bool:
    route = route.lower().strip()
    if section in IGSS_NOT_EVERYDAY_SECTIONS or section.split(".")[0] in IGSS_NOT_EVERYDAY_SECTIONS:
        return False
    return route in IGSS_EVERYDAY_ROUTES or route.startswith(("tópico", "topico"))


_UNFINISHED = re.compile(r"(?:\b(?:sin|con|de|del|y|o|a|para|la|el|al|en)|[/,(+-])$", re.IGNORECASE)


def _unfinished(name: str) -> bool:
    return bool(_UNFINISHED.search(name.strip())) or name.count("(") > name.count(")")


def parse_igss(text: str) -> list[ListEntry]:
    """The IGSS text (pypdf layout mode). Each medicine row starts with its level (I-IV) and
    code; the columns after that are name, form, route. A long name wraps onto lines of its
    own below the row, or above it when the row is centered in a tall cell.

    A name fragment between two rows with no blank line in between could belong to either.
    It stays with the row above when that name is unfinished ("...clorhidrato sin") or the
    fragment starts in lowercase ("preservante") or with "(" ("(Prostaglandinas E-2)");
    otherwise it goes to the row below."""
    entries: dict[str, ListEntry] = {}
    section = ""
    rows: list[dict] = []
    above: list[str] = []           # fragments that belong to the next row
    between: list[str] = []         # fragments right after a row, not yet placed
    name_col = -1

    def place_between(next_row_follows: bool) -> None:
        nonlocal between, above
        if not between:
            return
        prev = rows[-1]["name"] if rows else ""
        continues = between[0][:1].islower() or between[0].startswith("(")
        if rows and (not next_row_follows or _unfinished(prev) or continues):
            rows[-1]["name"] = " ".join([prev, *between])
        else:
            above = [*between, *above]
        between = []

    after_row = False
    for line in text.splitlines():
        if not line.strip():
            place_between(next_row_follows=False)
            after_row = False
            continue
        heading = IGSS_SECTION.match(line)
        if heading:
            place_between(next_row_follows=False)
            section, above, after_row = heading.group(1), [], False
            continue
        if IGSS_ROW.match(line):
            place_between(next_row_follows=True)
            segs = _segments(line)
            if len(segs) < 4:
                continue
            name_col = segs[2][0]
            rows.append({"name": " ".join([*above, segs[2][1]]), "form": segs[3][1],
                         "route": segs[4][1] if len(segs) > 4 else "", "section": section})
            above, after_row = [], True
            continue
        segs = _segments(line)
        if name_col >= 0 and segs and abs(segs[0][0] - name_col) <= NAME_COLUMN_SLACK:
            (between if after_row else above).append(segs[0][1])
    place_between(next_row_follows=False)

    for row in rows:
        if row["section"].split(".")[0] in IGSS_SKIPPED_SECTIONS:
            continue
        form_word = row["form"].split()[0].strip(",;") if row["form"] else ""
        _merge(entries, " ".join(row["name"].split()), row["section"],
               {form_word.capitalize()} if form_word else set(),
               _igss_everyday(row["route"], row["section"]))
    return list(entries.values())

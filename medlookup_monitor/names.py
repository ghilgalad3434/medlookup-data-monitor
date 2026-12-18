"""Medicine names, matched across English and Spanish.

MedLookup stores an English and a Spanish generic name; the WHO list is in English and the
Mexican and Guatemalan lists are in Spanish. Rather than keep a translation table, every name
is reduced to a *key* that comes out the same in both languages for most medicines:

    amoxicilina / amoxicillin               -> amoxicilin
    ácido acetilsalicílico / acetylsalicylic acid -> acetilsalicilic
    hidroclorotiazida / hydrochlorothiazide -> hidroclorotiasid

Salts and forms ("sodium", "clorhidrato", "trometamol") are dropped, because MedLookup lists
the medicine, not the salt. A combination becomes a sorted tuple of its parts, so
"amoxicillin + clavulanic acid" and "Amoxicilina / Ácido clavulánico" give the same key.

The rules are deliberately simple. A few names won't line up across languages
(chlorphenamine / clorfeniramina); those show up as possible gaps, which is the safe side.
"""

from __future__ import annotations

import re
import unicodedata

# Salt, ester and form words, in both languages, removed before comparing.
SALT_WORDS = frozenset("""
    sodium sodico sodica disodium disodico potassium potasico potasica calcium calcico calcica
    magnesium magnesico hydrochloride clorhidrato hydrobromide bromhidrato hcl hyclate hiclato
    sulfate sulphate sulfato bisulfate maleate maleato citrate citrato phosphate fosfato
    acetate acetato besylate besilato mesylate mesilato tartrate tartrato bitartrate bitartrato
    succinate succinato fumarate fumarato propionate propionato dipropionate dipropionato
    valerate valerato trometamol tromethamine hemihydrate hemihidrato monohydrate monohidrato
    dihydrate dihidrato trihydrate trihidrato anhydrous anhidro lactate lactato gluconate
    gluconato carbonate carbonato oxalate oxalato pamoate pamoato tosylate tosilato
    etanolato ethanolate micronized micronizado micronizada resinate resinato base
    bromide bromuro chloride cloruro iodide yoduro nitrate nitrato
    """.split())

# Small words that carry no meaning for matching.
FILLER_WORDS = frozenset("de del la el of the as en biosimilar biosimilars biosimilares".split())

# "acid" moves position between languages (ácido fólico / folic acid), so it is dropped.
ACID_WORDS = frozenset(("acid", "acido"))

# Separators between the parts of a combination. " y " and " con " are Spanish "and"/"with".
COMBO_SPLIT = re.compile(
    r"\s*(?:\+|/|,|;|\s[-–]\s|\band\b|\bwith\b|\by\b|\bcon\b|\be\b(?=\s+h?i))\s*")
# "Omeprazol o pantoprazol": either medicine, so each is a name of its own.
_ALTERNATIVES = re.compile(r"\s+(?:o|or)\s+")
_PARENS = re.compile(r"\(([^)]*)\)")
_NON_LETTERS = re.compile(r"[^a-z0-9 ]+")

# Spelling differences between English and Spanish drug names, applied in order.
_SPELLING = (
    ("ph", "f"), ("th", "t"), ("ch", "c"), ("rh", "r"), ("ae", "e"), ("y", "i"), ("ll", "l"), ("mm", "m"),
    ("nn", "n"), ("ss", "s"), ("tt", "t"), ("ff", "f"), ("cc", "c"), ("qu", "c"), ("k", "c"),
    ("z", "s"), ("ce", "se"), ("ci", "si"),
)


def strip_accents(text: str) -> str:
    """'Acetaminofén' -> 'acetaminofen' (lowercase, no accents)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _skeleton(word: str) -> str:
    """One word reduced to the form both languages share."""
    if word.endswith("ium"):
        word = word[:-3] + "io"     # ipratropium / ipratropio, rocuronium / rocuronio
    for old, new in _SPELLING:
        word = word.replace(old, new)
    # Spanish adds a final vowel (-ina, -ol-o, -eno) and English a final -e (-ine, -ide).
    if len(word) > 4:
        word = word.rstrip("aeo")
    return word


# US names (USAN) that differ from the international ones (INN) used in Latin America and by
# the WHO, plus a few common alternatives. Each group is one medicine; the first name is the
# one the key uses.
SYNONYMS = (
    ("paracetamol", "acetaminophen", "acetaminofen"),
    ("salbutamol", "albuterol"),
    ("levosalbutamol", "levalbuterol"),
    ("adrenaline", "epinephrine", "epinefrina", "adrenalina"),
    ("noradrenaline", "norepinephrine", "norepinefrina", "noradrenalina"),
    ("chlorphenamine", "chlorpheniramine", "clorfeniramina"),
    ("pethidine", "meperidine", "meperidina", "petidina"),
    ("glibenclamide", "glyburide", "glibenclamida"),
    ("ciclosporin", "cyclosporine", "ciclosporina"),
    ("rifampicin", "rifampin", "rifampicina"),
    ("metamizole", "dipyrone", "metamizol", "dipirona"),
    ("aspirin", "acetylsalicylic", "acetilsalicilico", "aspirina"),
    ("isoprenaline", "isoproterenol"),
    ("lignocaine", "lidocaine", "lidocaina"),
    ("frusemide", "furosemide", "furosemida"),
    ("colecalciferol", "cholecalciferol"),
    ("ergocalciferol", "calciferol"),
    ("hyoscine", "scopolamine", "hioscina", "escopolamina"),
    ("butylscopolamine", "butilhioscina", "butylhyoscine", "hioscina butilbromuro"),
    ("ondansetron",),
    ("mesalazine", "mesalamine", "mesalazina", "mesalamina"),
    ("tretinoin", "tretinoina"),
    ("phytomenadione", "phytonadione", "fitomenadiona"),
    ("benzylpenicillin", "penicillin g", "bencilpenicilina", "penicilina g"),
    ("orciprenaline", "metaproterenol"),
    ("dimenhydrinate", "dimenhidrinato"),
)


def part_key(part: str) -> str:
    """Key for one ingredient: words without salts or filler, skeletonized, sorted."""
    clean = _NON_LETTERS.sub(" ", strip_accents(part))
    words = [w for w in clean.split()
             if w not in SALT_WORDS and w not in FILLER_WORDS and w not in ACID_WORDS
             and not w.isdigit()]
    if not words:
        # The salt *is* the medicine ("sodium chloride", "magnesium hydroxide"): keep its words.
        words = [w for w in clean.split() if w not in FILLER_WORDS and not w.isdigit()]
    key = " ".join(sorted(_skeleton(w) for w in words))
    return _SYNONYM_KEYS.get(key, key)


def _parts_key(text: str) -> tuple[str, ...] | None:
    parts = {part_key(p) for p in COMBO_SPLIT.split(text)}
    parts.discard("")
    return tuple(sorted(parts)) if parts else None


def name_keys(name: str, whole_aliases: bool = True) -> set[tuple[str, ...]]:
    """Every key a name can be found by.

    "Paracetamol (acetaminofén)" gives one key for each spelling, so a list entry that says
    either one matches. In a combination, a part's other spelling counts too:
    "hidrocodona/paracetamol (acetaminofén)" matches "hydrocodone/acetaminophen". When the
    words in parentheses name the whole combination ("Trimetoprim con Sulfametoxazol
    (cotrimoxazol)"), that name is a key of its own. That reading is only safe for list
    entries: MedLookup's own names use whole_aliases=False, so "hidrocodona/paracetamol
    (acetaminofén)" on the site never counts as plain paracetamol.
    """
    if not name or not name.strip():
        return set()
    text = strip_accents(name)
    alternatives = _ALTERNATIVES.split(text)
    if len(alternatives) > 1 and "/" not in text and "+" not in text:
        keys: set[tuple[str, ...]] = set()
        for alternative in alternatives:
            keys |= name_keys(alternative, whole_aliases)
        return keys
    keys = set()

    # Each part with its own alternatives: "paracetamol (acetaminofen)" -> both spellings.
    options: list[list[str]] = []
    for part in COMBO_SPLIT.split(_PARENS.sub(lambda m: f"({m.group(1).replace('/', ' ')})", text)):
        outer = _PARENS.sub(" ", part)
        alternatives = [a for a in [outer, *_PARENS.findall(part)] if part_key(a)]
        if alternatives:
            options.append(alternatives)
    if options and len(options) <= 6:
        combos: list[list[str]] = [[]]
        for alternatives in options:
            combos = [c + [a] for c in combos for a in alternatives][:32]
        for combo in combos:
            keys.add(tuple(sorted({part_key(a) for a in combo})))

    # Words in parentheses that stand for the whole name.
    for inside in (_PARENS.findall(text) if whole_aliases else ()):
        key = _parts_key(inside)
        if key:
            keys.add(key)
    return keys


def _synonym_keys() -> dict[str, str]:
    """Each synonym's key -> the key of the group's first name. Built with the same rules as
    part_key (salt words dropped, skeletonized), so the table can be written in plain words."""
    table: dict[str, str] = {}
    for group in SYNONYMS:
        keys = [part_key(name) for name in group]
        for key in keys[1:]:
            table[key] = keys[0]
    return table


_SYNONYM_KEYS: dict[str, str] = {}
_SYNONYM_KEYS.update(_synonym_keys())


def display(name: str) -> str:
    """A list's name, tidied for the report: single spaces, first letter capitalized."""
    text = " ".join(name.split())
    return text[:1].upper() + text[1:]

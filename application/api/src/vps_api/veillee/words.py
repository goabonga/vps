# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Text made comparable, and the French of some English words.

The notices are in French: a word that somebody refuses in English is looked for in French.
"""

import re
import unicodedata

# What people refuse, and how the notices write it: patterns of plain text.
FRENCH = {
    "asbestos": r"(?:des)?amiant",
    "church": r"eglise",
    "demolition": r"(?:demoli|deconstruction)",
    "hospital": r"(?:hopita|hospitalier)",
    "lead paint": r"plomb\b",
    "new build": r"(?:neu(?:f|ve)s?\b|construction d')",
    "night work": r"(?:de nuit|travaux nocturnes)",
    "prison": r"(?:prison|penitentiaire)",
    "scaffolding": r"echafaudage",
    "sewer": r"(?:egout|eaux usees)",
    "swimming pool": r"piscine",
}


def plain(text: str) -> str:
    """ "Zinguerie d’Évreux" becomes "zinguerie d'evreux"."""
    text = text.replace("œ", "oe").replace("Œ", "OE").replace("’", "'")
    split = unicodedata.normalize("NFKD", text)
    kept = "".join(c for c in split if not unicodedata.combining(c))
    return " ".join(kept.lower().split())


def french_of(word: str) -> str:
    """The pattern of a refused word in a notice. A word that is not known is taken for French."""
    known = plain(word)
    stem = known.rstrip("s")
    if stem == "neuf":
        return r"neu(?:f|ve)s?\b"
    # "church", "sewers", "churches".
    for english in (known, stem, known.removesuffix("es")):
        if english in FRENCH:
            return FRENCH[english]
    return re.escape(stem)

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The towns of the official list, to find one by its name without asking anybody.

towns.tsv.gz holds the code and the name of each town that a published network serves. It comes
from DIS_COM_UDI_<year>.txt, in the yearly file of the ministry of health on data.gouv.fr (Licence
Ouverte 2.0). To write it again:

    python -m vps_api.carafe.towns DIS_COM_UDI_2026.txt
"""

import csv
import gzip
import re
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

LIST = Path(__file__).with_name("towns.tsv.gz")
SMALL = set(
    [
        "a",
        "au",
        "aux",
        "d",
        "de",
        "des",
        "du",
        "en",
        "et",
        "l",
        "la",
        "le",
        "les",
        "lès",
        "sous",
        "sur",
    ]
)
SHORT = {"ST": "SAINT", "STE": "SAINTE"}


@dataclass(frozen=True)
class Town:
    code: str
    name: str
    words: tuple[str, ...]

    @property
    def department(self) -> str:
        """The number that tells two towns of the same name apart."""
        return self.code[:3] if self.code.startswith("97") else self.code[:2]


def split(text: str) -> tuple[str, ...]:
    """The words of a name, without accents nor case: "St-Étienne" is SAINT ETIENNE."""
    plain = unicodedata.normalize("NFKD", text.replace("œ", "oe").replace("Œ", "OE"))
    kept = "".join(c for c in plain if not unicodedata.combining(c)).upper()
    return tuple(SHORT.get(word, word) for word in re.findall(r"[A-Z0-9]+", kept))


def readable(name: str) -> str:
    """ "HAVRE (LE)" is Le Havre, "SAINT-JEAN-D'ARVES" is Saint-Jean-d'Arves."""
    if match := re.fullmatch(r"(.+) \((.+)\)", name):
        article = match[2]
        name = article + ("" if article.endswith("'") else " ") + match[1]

    def case(match: re.Match[str]) -> str:
        word = match[0].lower()
        return word if match.start() and word in SMALL else word.capitalize()

    return re.sub(r"[^\W\d_]+", case, name)


@cache
def every() -> dict[str, Town]:
    with gzip.open(LIST, "rt", encoding="utf-8") as lines:
        rows = [line.rstrip("\n").split("\t") for line in lines]
    return {code: Town(code, name, split(name)) for code, name in rows}


def search(query: str, size: int) -> tuple[int, list[Town]]:
    """How many towns have these words, and the closest ones."""
    asked = split(query)
    if not asked:
        return 0, []
    if town := every().get(asked[0]):
        return 1, [town]
    found = []
    for town in every().values():
        words = town.words
        if words == asked:
            rank = 0
        elif words[: len(asked)] == asked:
            rank = 1
        elif all(any(word.startswith(part) for word in words) for part in asked):
            rank = 2 if words[0].startswith(asked[0]) else 3
        else:
            continue
        found.append((rank, len(words), town.name, town.code, town))
    found.sort(key=lambda item: item[:4])
    return len(found), [item[4] for item in found[:size]]


def write(source: Path) -> None:
    with source.open(encoding="utf-8", newline="") as file:
        towns = {row["inseecommune"]: row["nomcommune"] for row in csv.DictReader(file)}
    lines = "".join(
        f"{code}\t{readable(name)}\n" for code, name in sorted(towns.items())
    )
    # Without the date: the same list gives the same file.
    LIST.write_bytes(gzip.compress(lines.encode(), mtime=0))


if __name__ == "__main__":
    write(Path(sys.argv[1]))

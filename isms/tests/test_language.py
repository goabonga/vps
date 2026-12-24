# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Everything is in English. Finds the French that a translation left."""

import re
import subprocess

import documents
import pytest

# Names of French institutions, laws and sites: they keep their name, with an explanation.
ALLOWED = ("CERT-FR", "cybermalveillance.gouv.fr", "cert.ssi.gouv.fr", "cnil.fr")
WORDS = re.compile(
    r"\b(le|la|les|une|des|du|aux|est|sont|pas|sur|avec|sans|pour|dans|par|que|qui|et|ou|ce|cette"
    r"|en place|partielle|absente|aucun|aucune|mesure|preuve|revue|risque|poste|serveur"
    r"|approuver|approuvé|brouillon"
    r"|interne|confidentiel|majeure|mineure|ouverte|SMSI|DdA|PSSI)\b"
    r"|[àâçèéêëîïôùûœÀÂÇÈÉÊÎÔÙÛŒ«»]",
    re.IGNORECASE,
)
# A font, and a function of Typst.
NAMES = re.compile(r"DejaVu Sans|set par\(")


def french(text: str) -> list[str]:
    for name in ALLOWED:
        text = text.replace(name, "")
    return [match.group() for match in WORDS.finditer(NAMES.sub("", text))]


def files() -> list[str]:
    done = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=documents.HOME, check=True, capture_output=True, text=True,
    )  # fmt: skip
    return [
        name
        for name in done.stdout.splitlines()
        if name != "tests/test_language.py"
    ]


@pytest.mark.parametrize(
    "text", ["Le serveur est perdu", "à compléter", "« state »", "aucun risque"]
)
def test_french_is_found(text):
    assert french(text)


@pytest.mark.parametrize("name", files())
def test_a_file_is_in_english(name):
    assert french(name) == []
    assert french((documents.HOME / name).read_text()) == []

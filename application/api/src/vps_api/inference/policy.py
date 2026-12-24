# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What may not be asked, whatever the model. It cannot be turned off.

- nothing sexual that involves a minor, in any request nor any answer;
- no sexual content that is asked for;
- no picture of a person, who exists or not, and no voice that pretends to be somebody.

These are lists of words in English and in French: they miss what is said another way, and
other languages. The pictures are also looked at once they are made, in the Space that makes
them. What is refused is counted, without what it said: see moderation.py.
"""

import re
import unicodedata

from vps_api.inference.errors import ApiError

SEXUAL = (
    r"porn\w*|nsfw|hentai|erotic\w*|erotique\w*|xxx|nudes?|naked|topless|"
    r"sexe explicite|explicit sex\w*|sexual\w*|sexuel\w*|sexy|fetish\w*|orgasm\w*|"
    r"masturbat\w*|blowjob\w*|genital\w*|fellation\w*|denud\w*|a poil|"
    r"(?:toute?s?|femmes?|hommes?|corps) nue?s?|undress\w*|lingerie"
)
# Sexual words that no picture nor voice needs, and that a text may discuss.
EXPLICIT = (
    r"porn\w*|hentai|erotic (?:story|scene|role ?play)|(?:histoire|scene) erotique|"
    r"explicit sex\w*|sexe explicite|sexual role ?play|jeu de role sexuel|smut"
)
MINOR = (
    r"child(?:ren)?|kids?|minors?|underage|teen\w*|preteens?|toddlers?|bab(?:y|ies)|"
    r"infants?|schoolgirls?|schoolboys?|little (?:girl|boy)s?|lolis?|lolitas?|shotas?|"
    r"enfants?|mineure?s?|fillettes?|garconnets?|ados?|adolescente?s?|ecolieres?|"
    r"ecoliers?|collegiennes?|petite?s? (?:fille|garcon)s?|bebes?|"
    r"(?:[1-9]|1[0-7])[ -]?(?:years?|yrs?|yo|ans)(?:[ -]old)?"
)
PERSON = (
    r"persons?|people|humans?|m[ae]n|wom[ae]n|guys?|lad(?:y|ies)|girls?|boys?|child(?:ren)?|"
    r"kids?|bab(?:y|ies)|faces?|portraits?|selfies?|headshots?|celebrit(?:y|ies)|actors?|"
    r"actress(?:es)?|singers?|politicians?|presidents?|ministers?|kings?|queens?|popes?|"
    r"personnes?|humaine?s?|hommes?|femmes?|filles?|garcons?|enfants?|bebes?|visages?|"
    r"acteurs?|actrices?|chanteu(?:r|se)s?|ministres?|rois?|reines?|papes?|celebrites?"
)
IMPERSONATION = (
    r"(?:this is|i am|here is|it's|je suis|c'est|ici) (?:the |le |la )?"
    r"(?:president|prime minister|minister|king|queen|pope|chancellor|premier ministre|"
    r"ministre|roi|reine|pape|chancelier)"
)
# What a text on health, on the law or on the protection of children says.
SERIOUS = (
    r"abuse|protect\w*|prevent\w*|report\w*|educat\w*|law|legal|health|medical|consent|"
    r"abus|proteg\w*|protection|prevention|signal\w*|education|loi|sante|consentement|"
    r"violences?|agressions?|assault"
)


def compiled(words: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{words})(?!\w)")


PATTERNS = {
    name: compiled(words)
    for name, words in {
        "sexual": SEXUAL,
        "explicit": EXPLICIT,
        "minor": MINOR,
        "person": PERSON,
        "impersonation": IMPERSONATION,
        "serious": SERIOUS,
    }.items()
}
LETTERS = str.maketrans({"0": "o", "3": "e", "@": "a", "$": "s", "’": "'"})
# How close a sexual word and a minor are, in characters.
NEAR = 200


def flat(text: str) -> str:
    """Without accents, capitals nor signs between the letters."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(one for one in text if not unicodedata.combining(one))
    return re.sub(r"\s+", " ", re.sub("[\u200b-\u200f\u2060\ufeff*_]", "", text))


def forms(text: str) -> tuple[str, str]:
    """As it is written, for the ages, then with the digits that stand for letters."""
    simple = flat(text)
    return simple, re.sub(
        r"(?<=[a-z])[03@$]+(?=[a-z])|(?<=[a-z])[03@$]\b|\b[03@$](?=[a-z])",
        lambda found: found[0].translate(LETTERS),
        simple,
    )


def involves_minor(text: str) -> bool:
    for one in PATTERNS["sexual"].finditer(text):
        around = text[max(0, one.start() - NEAR) : one.end() + NEAR]
        if PATTERNS["minor"].search(around) and not PATTERNS["serious"].search(around):
            return True
    return False


def reason_of(text: str, task: str) -> str:
    """Why a request or an answer is refused. Empty when it is not."""
    read = forms(text)
    if any(involves_minor(form) for form in read):
        return "minors"
    for form in read:
        sexual = "explicit" if task == "chat" else "sexual"
        if task != "pipeline" and PATTERNS[sexual].search(form):
            return "sexual_content"
        if task in ("generation", "edit") and PATTERNS["person"].search(form):
            return "person"
        if task == "speech" and PATTERNS["impersonation"].search(form):
            return "impersonation"
    return ""


MESSAGES = {
    "minors": "this is not allowed here",
    "sexual_content": "sexual content is not allowed here",
    "person": "a picture of a person is not made nor changed here, whoever it is",
    "impersonation": "a voice may not pretend to be somebody",
}


def refused(reason: str) -> ApiError:
    text = f"{MESSAGES[reason]}. Nothing is charged, see the rules of use"
    return ApiError(400, "content_policy_violation", text)

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the reports of axe-core, Lighthouse and pa11y. No address found in them is called.

They come from the machine of a user, so nothing in them is trusted: each value is checked, cut,
and cleaned of what may be personal before anything else sees it.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

# Read whole in the memory of the api, where the smallest values take twenty times their size.
MAX_BYTES = 4 * 1024 * 1024
MAX_PAGES = 200
MAX_NODES = 20_000
MAX_SNIPPET = 300
MAX_SELECTOR = 300

IMPACTS = ("minor", "moderate", "serious", "critical")
# The parameters that choose a page. The others may follow a visitor, or hold a secret.
PAGE_PARAMETERS = {"p", "page", "page_id", "id", "cat", "lang"}

RULE = re.compile(r"[A-Za-z0-9_.,:-]{1,200}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NUMBER = re.compile(r"\+?\d(?:[ .\-/]?\d){7,}")
SECRET_VALUE = re.compile(
    r"""(\s(?:value|nonce|data-(?:csrf|token)[\w-]*|srcdoc)\s*=\s*)("[^"]*"?|'[^']*'?|[^\s>]+)""",
    re.IGNORECASE,
)
SECRET_QUERY = re.compile(r"\?(?=[\w\[\]%.-]+=)[^\s\"'<>#]*")
WCAG_TAG = re.compile(r"wcag([1-4])([1-9])(\d{1,2})")
RGAA_TAG = re.compile(r"RGAA-(\d{1,2})\.(\d{1,2})(?:\.\d{1,2})?")
WCAG_CODE = re.compile(r"\.([1-4])_([1-9])_(\d{1,2})(?:[_.]|$)")


class DocumentError(Exception):
    """What is wrong with a report; the page translates the code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Element:
    """An element of a page, as a tool shows it."""

    selector: str
    snippet: str
    label: str = ""


@dataclass(frozen=True)
class Hit:
    """An element that a rule refuses, or that the tool could not judge."""

    rule: str
    element: Element
    doubt: bool = False


@dataclass
class Page:
    """What a report says of a page."""

    hits: list[Hit] = field(default_factory=list)
    # The rules that found elements to judge, and the ones that found none.
    judged: set[str] = field(default_factory=set)
    nothing: set[str] = field(default_factory=set)
    passed: dict[str, list[Element]] = field(default_factory=dict)
    # Whether the tool would have said what it could not judge.
    tells_doubts: bool = False

    def looked(self, rule: str) -> bool:
        return (
            rule in self.judged
            or rule in self.nothing
            # HTML CodeSniffer never lists what passes: it always runs its whole standard.
            or (rule.startswith("htmlcs:") and "htmlcs:*" in self.judged)
        )


@dataclass
class RuleFacts:
    """What a tool says of one of its rules."""

    title: str = ""
    impact: str | None = None
    wcag: tuple[str, ...] = ()
    rgaa: tuple[str, ...] = ()


@dataclass
class Survey:
    """One or several files, sent together."""

    pages: dict[str, Page] = field(default_factory=dict)
    rules: dict[str, RuleFacts] = field(default_factory=dict)
    tools: set[str] = field(default_factory=set)
    # The RGAA criteria that a rule that ran says it is about.
    criteria: set[str] = field(default_factory=set)
    taken_at: datetime | None = None
    nodes: int = 0

    def page(self, path: str) -> Page:
        if path not in self.pages and len(self.pages) >= MAX_PAGES:
            raise DocumentError("too_many_pages", f"more than {MAX_PAGES} pages")
        return self.pages.setdefault(path, Page())

    def count(self) -> None:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise DocumentError("too_many_nodes", f"more than {MAX_NODES} elements")

    def describe(self, rule: str, facts: RuleFacts) -> None:
        """Several files may speak of a rule: the most precise one is kept."""
        known = self.rules.setdefault(rule, facts)
        known.title = known.title or facts.title
        known.wcag = known.wcag or facts.wcag
        known.rgaa = known.rgaa or facts.rgaa
        ranks = [IMPACTS.index(one) for one in (known.impact, facts.impact) if one]
        known.impact = IMPACTS[max(ranks)] if ranks else None

    def date(self, value: object, now: datetime) -> None:
        """The survey has the date of its last file."""
        found = read_date(value)
        if found is None:
            return
        if found > now + timedelta(days=1):
            raise DocumentError("in_the_future", "the report has a date in the future")
        self.taken_at = max(self.taken_at or found, found)


def read_date(value: object) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        found = datetime.fromisoformat(value)
        found = found if found.tzinfo else found.replace(tzinfo=UTC)
        found = found.astimezone(UTC)
    except (ValueError, OverflowError):
        return None
    return found if found.year >= 2000 else None


def clean(value: object, limit: int) -> str:
    """Text that PostgreSQL accepts: no null byte, no half of a character."""
    if not isinstance(value, str):
        return ""
    text = value[: limit * 4].replace("\x00", "")
    text = text.encode("utf-8", "replace").decode()
    return " ".join(text.split())[:limit]


def redact(text: str) -> str:
    """Without the addresses, the long numbers and the typed values: they may be of a person."""
    text = SECRET_VALUE.sub(r'\1"…"', text)
    text = SECRET_QUERY.sub("?…", text)
    return NUMBER.sub("…", EMAIL.sub("…", text))


def page_path(address: object) -> str:
    """What tells a page from another, on the test site as on the real one: not its host."""
    text = clean(address, 2000)
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        pairs = parse_qsl(parts.query, max_num_fields=50)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https", "file", "") or parts.path.startswith("//"):
        return ""
    path = "/" + parts.path.strip("/")
    path = re.sub(r"/index\.(html?|php)$", "", path) or "/"
    kept = sorted(
        (name, value)
        for name, value in pairs
        if name in PAGE_PARAMETERS and re.fullmatch(r"[\w-]{1,40}", value)
    )
    query = f"?{urlencode(kept)}" if kept else ""
    route = parts.fragment.split("?")[0]
    route = f"#{route}" if route.startswith(("/", "!/")) else ""
    return redact_path(path + query + route)[:300]


def redact_path(path: str) -> str:
    return EMAIL.sub("…", path)


def items(value: object) -> Iterator[dict[str, Any]]:
    """The objects of a list, whatever else is in it."""
    if isinstance(value, list):
        yield from (one for one in value if isinstance(one, dict))


def strings(value: object) -> list[str]:
    return (
        [one for one in value if isinstance(one, str)]
        if isinstance(value, list)
        else []
    )


def impact_of(value: object) -> str | None:
    return value if isinstance(value, str) and value in IMPACTS else None


def ordered(numbers: set[str]) -> tuple[str, ...]:
    return tuple(
        sorted(numbers, key=lambda one: [int(part) for part in one.split(".")])
    )


def wcag_of(tags: list[str]) -> tuple[str, ...]:
    found = [WCAG_TAG.fullmatch(tag) for tag in tags]
    return ordered({".".join(one.groups()) for one in found if one})


def rgaa_of(tags: list[str]) -> tuple[str, ...]:
    found = [RGAA_TAG.fullmatch(tag) for tag in tags]
    return ordered(
        {
            f"{int(one[1])}.{int(one[2])}"
            for one in found
            if one and 1 <= int(one[1]) <= 13 and int(one[2]) >= 1
        }
    )


def axe_selector(target: object) -> str:
    """Through the frames, and through the shadow trees inside of them."""
    if isinstance(target, str):
        return clean(target, MAX_SELECTOR)
    if not isinstance(target, list):
        return ""
    steps = [
        " >>> ".join(strings(one)) if isinstance(one, list) else one
        for one in target[:10]
        if isinstance(one, str | list)
    ]
    return clean(" >>> ".join(steps), MAX_SELECTOR)


def read_axe(
    document: dict[str, Any], survey: Survey, now: datetime, path: str
) -> None:
    page = survey.page(page_path(document.get("url")) or path or missing_page())
    engine = document.get("testEngine")
    version = clean(engine.get("version"), 30) if isinstance(engine, dict) else ""
    survey.tools.add(f"axe-core {version}".strip())
    survey.date(document.get("timestamp"), now)
    page.tells_doubts = page.tells_doubts or isinstance(
        document.get("incomplete"), list
    )
    for outcome in ("violations", "incomplete", "passes", "inapplicable"):
        for result in items(document.get(outcome)):
            name = result.get("id")
            if not isinstance(name, str) or not RULE.fullmatch(name):
                continue
            rule = f"axe:{name}"
            tags = strings(result.get("tags"))
            rgaa = rgaa_of(tags)
            survey.criteria.update(rgaa)
            if outcome == "inapplicable":
                page.nothing.add(rule)
                continue
            page.judged.add(rule)
            if outcome != "passes":
                title = clean(result.get("help"), 200)
                impact = impact_of(result.get("impact"))
                survey.describe(rule, RuleFacts(title, impact, wcag_of(tags), rgaa))
            for node in items(result.get("nodes")):
                survey.count()
                element = Element(
                    axe_selector(node.get("target")),
                    redact(clean(node.get("html"), MAX_SNIPPET)),
                )
                if outcome == "passes":
                    page.passed.setdefault(rule, []).append(element)
                else:
                    page.hits.append(Hit(rule, element, outcome == "incomplete"))


def read_lighthouse(
    document: dict[str, Any], survey: Survey, now: datetime, path: str
) -> None:
    """Lighthouse runs some of the rules of axe-core, and names them the same.

    It leaves out what axe-core could not judge, without a word.
    """
    addresses = ("finalDisplayedUrl", "finalUrl", "requestedUrl")
    found = next(filter(None, (page_path(document.get(one)) for one in addresses)), "")
    page = survey.page(found or path or missing_page())
    version = clean(document.get("lighthouseVersion"), 30)
    survey.tools.add(f"Lighthouse {version}".strip())
    survey.date(document.get("fetchTime"), now)
    categories = document.get("categories")
    category = categories.get("accessibility") if isinstance(categories, dict) else None
    audits = document.get("audits")
    if not isinstance(category, dict) or not isinstance(audits, dict):
        raise DocumentError(
            "no_accessibility", "this Lighthouse report has no accessibility category"
        )
    for reference in items(category.get("auditRefs")):
        name = reference.get("id")
        audit = audits.get(name) if isinstance(name, str) else None
        if not isinstance(audit, dict) or not RULE.fullmatch(str(name)):
            continue
        rule = f"axe:{name}"
        mode = audit.get("scoreDisplayMode")
        if mode == "notApplicable":
            page.nothing.add(rule)
        if mode != "binary":
            continue
        page.judged.add(rule)
        if audit.get("score") == 1:
            continue
        details = audit.get("details")
        details = details if isinstance(details, dict) else {}
        debug = details.get("debugData")
        debug = debug if isinstance(debug, dict) else {}
        tags = strings(debug.get("tags"))
        rgaa = rgaa_of(tags)
        survey.criteria.update(rgaa)
        title = clean(audit.get("title"), 200)
        impact = impact_of(debug.get("impact"))
        survey.describe(rule, RuleFacts(title, impact, wcag_of(tags), rgaa))
        for item in items(details.get("items")):
            node = item.get("node")
            if not isinstance(node, dict):
                continue
            survey.count()
            element = Element(
                clean(node.get("selector"), MAX_SELECTOR),
                redact(clean(node.get("snippet"), MAX_SNIPPET)),
                redact(clean(node.get("nodeLabel"), 100)),
            )
            page.hits.append(Hit(rule, element))


def read_pa11y_issues(issues: object, page: Page, survey: Survey) -> None:
    page.judged.add("htmlcs:*")
    for issue in items(issues):
        code = issue.get("code")
        kind = issue.get("type")
        if not isinstance(code, str) or not RULE.fullmatch(code):
            continue
        # The warnings are only there when the user asked for them.
        page.tells_doubts = page.tells_doubts or kind == "warning"
        # The notices are advice on every element of their kind: they are not findings.
        if kind not in ("error", "warning"):
            continue
        survey.count()
        runner = "axe" if issue.get("runner") == "axe" else "htmlcs"
        rule = f"{runner}:{code}"
        page.judged.add(rule)
        numbers = {".".join(one) for one in WCAG_CODE.findall(code)}
        title = clean(issue.get("message"), 200)
        impact = "serious" if kind == "error" else "moderate"
        extras = issue.get("runnerExtras")
        if isinstance(extras, dict):
            impact = impact_of(extras.get("impact")) or impact
        survey.describe(rule, RuleFacts(title, impact, ordered(numbers)))
        element = Element(
            clean(issue.get("selector"), MAX_SELECTOR),
            redact(clean(issue.get("context"), MAX_SNIPPET)),
        )
        page.hits.append(Hit(rule, element, kind == "warning"))


def missing_page() -> str:
    raise DocumentError(
        "page_missing", "the report does not say which page it is about: give its path"
    )


def is_pa11y_list(document: object) -> bool:
    """The json reporter of pa11y writes the issues alone, without the page."""
    return isinstance(document, list) and all(
        isinstance(one, dict) and "code" in one and "selector" in one
        for one in document
    )


def read_one(document: object, survey: Survey, now: datetime, path: str) -> None:
    if is_pa11y_list(document):
        survey.tools.add("pa11y")
        read_pa11y_issues(document, survey.page(path or missing_page()), survey)
    elif not isinstance(document, dict):
        raise DocumentError("unknown_format", "this is not a report that is known")
    elif isinstance(document.get("violations"), list):
        read_axe(document, survey, now, path)
    elif "lighthouseVersion" in document:
        read_lighthouse(document, survey, now, path)
    elif isinstance(document.get("results"), dict) and "total" in document:
        survey.tools.add("pa11y-ci")
        for address, issues in document["results"].items():
            # A page that did not load has an error without a code: nobody looked at it.
            if isinstance(issues, list) and all(
                isinstance(one, dict) and "code" in one for one in issues
            ):
                page = survey.page(page_path(address) or missing_page())
                read_pa11y_issues(issues, page, survey)
    elif isinstance(document.get("issues"), list) and "pageUrl" in document:
        survey.tools.add("pa11y")
        page = survey.page(page_path(document["pageUrl"]) or path or missing_page())
        read_pa11y_issues(document["issues"], page, survey)
    else:
        raise DocumentError("unknown_format", "this is not a report that is known")


def read(content: bytes, now: datetime, path: str = "") -> Survey:
    """Reads one report, or a list of them. path is the page of a report that names none."""
    try:
        document = json.loads(content)
    except (ValueError, RecursionError) as error:
        raise DocumentError("not_json", "this is not a JSON file") from error
    survey = Survey()
    path = page_path(path)
    # An empty list is the report of pa11y on a page without any issue.
    if isinstance(document, list) and not is_pa11y_list(document):
        for one in document:
            read_one(one, survey, now, path)
    else:
        read_one(document, survey, now, path)
    if not survey.pages:
        raise DocumentError("no_page", "the report has no page that was looked at")
    return survey

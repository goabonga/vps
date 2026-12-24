# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Replays what is known of a fault, to say where it stands.

Nothing is corrected because it is not seen any more: the page must have been looked at, with
the same rule.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

# What a report says of a fault on a page.
#   seen     the rule refuses the element
#   doubt    the tool could not judge it
#   passed   the element is still there, and the rule accepts it
#   absent   the rule ran, and the element is not among what it refuses
#   gone     the page has nothing left that the rule could judge
Outcome = Literal["seen", "doubt", "passed", "absent", "gone"]
# From the strongest proof to the weakest one.
PROOFS = ("human", "passed", "absent", "gone")

# What a person says. "verified" and "still" are for a fault that they looked at themselves.
Kind = Literal[
    "comment", "claimed", "verified", "still", "confirmed", "dismissed", "reopened"
]
State = Literal["open", "returned", "claimed", "doubt", "fixed", "dismissed"]


@dataclass(frozen=True)
class Seen:
    report: int
    page: str
    outcome: Outcome
    count: int = 0


@dataclass(frozen=True)
class Said:
    at: datetime
    kind: Kind


@dataclass(frozen=True)
class Taken:
    """A report of the site, in the order of their numbers."""

    number: int
    at: datetime


@dataclass
class Story:
    state: State = "open"
    # The pages where the fault still is, with its last count.
    open_pages: dict[str, int] = field(default_factory=dict)
    # The pages where it is corrected, with the proof.
    closed_pages: dict[str, str] = field(default_factory=dict)
    # How many times it came back after a correction.
    returns: int = 0
    # Somebody said that it was corrected, and a later report still found it.
    contradicted: bool = False
    fixed_at: datetime | None = None
    last_seen: int | None = None
    # Whether a tool or a person was certain once. Else it is only a doubt.
    sure: bool = True
    # One letter for each report: seen, doubt, partly corrected, fixed, away, not looked at.
    thread: str = ""

    @property
    def proof(self) -> str | None:
        """The weakest proof of a correction is the one to show."""
        if self.state != "fixed":
            return None
        ranks = [PROOFS.index(one) for one in self.closed_pages.values()]
        return PROOFS[max(ranks)] if ranks else "human"


def replay(
    reports: list[Taken], seen: list[Seen], said: list[Said], human_pages: list[str]
) -> Story:
    """human_pages are the ones of a fault that a person found, without any report."""
    story = Story(open_pages=dict.fromkeys(human_pages, 1))
    by_report: dict[int, dict[str, Seen]] = {}
    for one in seen:
        pages = by_report.setdefault(one.report, {})
        known = pages.get(one.page)
        # Several looks of a fault on a page: what is wrong counts first.
        if known is None or rank(one) < rank(known):
            pages[one.page] = one
    started = sure = bool(human_pages)
    fixed = claimed = dismissed = False
    events: list[tuple[datetime, int, Taken | Said]] = [
        *((one.at, 0, one) for one in reports),
        *((one.at, 1, one) for one in said),
    ]
    for _, _, event in sorted(events, key=lambda event: event[:2]):
        if isinstance(event, Said):
            if event.kind == "verified":
                story.closed_pages.update(dict.fromkeys(story.open_pages, "human"))
                story.open_pages = {}
                fixed, claimed, story.fixed_at = True, False, event.at
            elif event.kind == "still":
                story.contradicted = story.contradicted or claimed
                claimed = False
                if fixed:
                    fixed = False
                    story.returns += 1
                    story.open_pages = dict.fromkeys(story.closed_pages, 1)
                    story.closed_pages = {}
            elif event.kind == "claimed":
                claimed, story.contradicted = not fixed, False
            elif event.kind == "confirmed":
                sure, dismissed = True, False
            elif event.kind in ("dismissed", "reopened"):
                dismissed = event.kind == "dismissed"
            continue

        pages = by_report.get(event.number, {})
        found = {k: one for k, one in pages.items() if one.outcome in ("seen", "doubt")}
        closed = {k: one for k, one in pages.items() if k not in found}
        for path, one in closed.items():
            if story.open_pages.pop(path, None) is not None:
                story.closed_pages[path] = one.outcome
        if found:
            # Also when it was only corrected on some pages, and comes back on one of them.
            if fixed or found.keys() & story.closed_pages.keys():
                fixed = False
                story.returns += 1
            story.contradicted = story.contradicted or claimed
            claimed = False
            story.last_seen = event.number
            for path, one in found.items():
                story.open_pages[path] = one.count
                story.closed_pages.pop(path, None)
            certain = any(one.outcome == "seen" for one in found.values())
            sure = sure or certain
            story.thread += "x" if certain else "?"
        elif closed and not story.open_pages and not fixed:
            fixed, claimed, story.fixed_at = True, False, event.at
            story.thread += "o"
        elif closed:
            story.thread += "~"
        elif fixed:
            story.thread += "="
        else:
            story.thread += "." if started else " "
        started = started or bool(found)

    story.sure = sure
    if dismissed:
        story.state = "dismissed"
    elif fixed:
        story.state = "fixed"
    elif not sure:
        story.state = "doubt"
    elif claimed:
        story.state = "claimed"
    elif story.returns:
        story.state = "returned"
    if not fixed:
        story.fixed_at = None
    return story


def rank(one: Seen) -> int:
    return ("seen", "doubt", "gone", "absent", "passed").index(one.outcome)

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the volunteers and the shifts that a coordinator pastes from a spreadsheet.

The first line names the columns, in any order. A cell that holds a list separates
its values with commas or slashes. What cannot be read is told line by line: nothing is guessed.
"""

import csv
import io
import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta

MAX_PEOPLE = 250
MAX_SHIFTS = 500
MAX_POSTS = 60
MAX_STAFF = 60
MAX_DAYS = 31
MAX_ERRORS = 20
MAX_LIST = 20
MAX_HOURS = 16
MAX_CIRCLE = 6

NAME, CONTACT, WORD = 60, 100, 40

PEOPLE_COLUMNS = {
    "name": "name",
    "volunteer": "name",
    "contact": "contact",
    "phone": "contact",
    "skills": "skills",
    "skill": "skills",
    "with": "friends",
    "wishes": "wishes",
    "refuses": "refuses",
    "stands in": "standby",
    "away": "away",
}
SHIFT_COLUMNS = {
    "post": "post",
    "place": "place",
    "day": "day",
    "date": "day",
    "start": "start",
    "end": "end",
    "needed": "needed",
    "minimum": "minimum",
    "skill": "skill",
    "team": "team",
}
YES = {"yes", "y", "x", "1"}
NO = {"", "no", "n", "0"}

DAY = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})/(\d{1,2})/(\d{4})", re.ASCII)
HOUR = re.compile(r"(\d{1,2})(?:[h:](\d{2})?)?", re.ASCII)
Window = tuple[datetime, datetime]


@dataclass(frozen=True)
class Problem:
    """What is wrong in a line. The interface explains the code."""

    sheet: str
    line: int
    code: str
    value: str = ""


class SheetError(ValueError):
    def __init__(self, problems: list[Problem]) -> None:
        super().__init__(f"{len(problems)} lines cannot be read")
        self.problems = problems[:MAX_ERRORS]


@dataclass
class Volunteer:
    name: str
    contact: str = ""
    skills: list[str] = field(default_factory=list)
    friends: list[str] = field(default_factory=list)
    wishes: list[str] = field(default_factory=list)
    refuses: list[str] = field(default_factory=list)
    standby: bool = False
    away: list[Window] = field(default_factory=list)
    circle: str = ""


@dataclass(frozen=True)
class Post:
    name: str
    place: str
    skill: str


@dataclass
class Row:
    """A shift."""

    post: str
    starts_at: datetime
    ends_at: datetime
    needed: int
    minimum: int
    team: list[str]


@dataclass
class Sheets:
    people: list[Volunteer]
    posts: list[Post]
    shifts: list[Row]


def key(text: str) -> str:
    """The same for "Léa  Martin" and "lea martin"."""
    letters = unicodedata.normalize("NFKD", text.casefold())
    kept = "".join(one for one in letters if not unicodedata.combining(one))
    return " ".join(kept.split())


class Cells:
    """The cells of a line, that note what they cannot read."""

    def __init__(
        self, sheet: str, line: int, cells: dict[str, str], problems: list[Problem]
    ) -> None:
        self.sheet, self.line, self.cells = sheet, line, cells
        self.problems = problems

    def wrong(self, code: str, value: str = "") -> None:
        self.problems.append(Problem(self.sheet, self.line, code, value[:NAME]))

    def text(self, column: str, longest: int, needed: bool = False) -> str:
        value = " ".join(self.cells.get(column, "").split())
        if needed and not value:
            self.wrong(f"no_{column}")
        if len(value) > longest:
            self.wrong("too_long", value)
            return value[:longest]
        if not value.isprintable():
            self.wrong("unreadable")
            return ""
        return value

    def words(
        self, column: str, longest: int = WORD, separators: str = "[,/|]"
    ) -> list[str]:
        """The values of a list, once each."""
        value = self.text(column, 2000)
        words = {key(one): " ".join(one.split()) for one in re.split(separators, value)}
        words.pop("", None)
        if len(words) > MAX_STAFF or any(len(one) > longest for one in words.values()):
            self.wrong("too_long", value)
            return []
        return list(words.values())

    def number(self, column: str, default: int) -> int:
        value = self.text(column, 10)
        if not value:
            return default
        if not re.fullmatch(r"\d{1,3}", value, re.ASCII) or int(value) > MAX_STAFF:
            self.wrong("bad_number", value)
            return default
        return int(value)


def read_day(text: str) -> datetime:
    found = DAY.fullmatch(text.strip())
    if not found:
        raise ValueError(text)
    first = found.group(1, 2, 3)
    year, month, day = first if first[0] else found.group(6, 5, 4)
    read = datetime(int(year), int(month), int(day))
    if not 2000 <= read.year <= 2100:
        raise ValueError(text)
    return read


def read_hour(text: str) -> timedelta:
    """14:30, 14h30, 14h or 14. Midnight is 0 or 24."""
    found = HOUR.fullmatch(text.strip().lower())
    hours, rest = (int(one or 0) for one in found.groups()) if found else (99, 0)
    if hours * 60 + rest > 24 * 60 or rest > 59:
        raise ValueError(text)
    return timedelta(hours=hours, minutes=rest)


def between(day: datetime, start: timedelta, end: timedelta) -> Window:
    """An end that is not after the start is on the next day."""
    return day + start, day + end + timedelta(days=1 if end <= start else 0)


def read_window(text: str) -> Window:
    """A whole day, or some hours of it: 13/06/2027, or 13/06/2027 18:00-23:00."""
    day, _, hours = text.strip().partition(" ")
    if not hours:
        return read_day(day), read_day(day) + timedelta(days=1)
    start, dash, end = hours.partition("-")
    if not dash:
        raise ValueError(text)
    return between(read_day(day), read_hour(start), read_hour(end))


def _lines(
    sheet: str, text: str, columns: dict[str, str], problems: list[Problem]
) -> Iterator[Cells]:
    """The lines under the one that names the columns."""
    first = text.lstrip("\ufeff\r\n").partition("\n")[0]
    delimiter = max("\t;,", key=first.count)
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter)
    names: list[str] | None = None
    try:
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if names is None:
                names = [columns.get(key(cell), "") for cell in cells]
                for cell, name in zip(cells, names, strict=True):
                    if cell.strip() and not name:
                        problems.append(
                            Problem(sheet, 1, "unknown_column", cell.strip()[:NAME])
                        )
                known = [name for name in names if name]
                if len(known) != len(set(known)):
                    problems.append(Problem(sheet, 1, "column_twice"))
                continue
            values = zip(names, cells, strict=False)
            line = {name: cell for name, cell in values if name}
            yield Cells(sheet, reader.line_num, line, problems)
    except csv.Error:
        problems.append(Problem(sheet, reader.line_num, "unreadable"))


def _volunteer(cells: Cells) -> Volunteer:
    away = []
    for one in cells.words("away", separators="[,|]"):
        try:
            away.append(read_window(one))
        except ValueError:
            cells.wrong("bad_away", one)
    standby = key(cells.text("standby", 10))
    if standby not in YES | NO:
        cells.wrong("bad_yes_no", standby)
    return Volunteer(
        name=cells.text("name", NAME, needed=True),
        contact=cells.text("contact", CONTACT),
        skills=[key(one) for one in cells.words("skills")],
        friends=cells.words("friends", NAME),
        wishes=cells.words("wishes", NAME),
        refuses=cells.words("refuses", NAME),
        standby=standby in YES,
        away=away[:MAX_LIST],
    )


def _shift(cells: Cells, posts: dict[str, Post]) -> Row | None:
    name = cells.text("post", NAME, needed=True)
    post = Post(name, cells.text("place", NAME), key(cells.text("skill", WORD)))
    known = posts.setdefault(key(name), post)
    if (post.skill and post.skill != known.skill) or (
        post.place and post.place != known.place
    ):
        cells.wrong("two_posts", name)
    needed = cells.number("needed", 1)
    minimum = cells.number("minimum", needed)
    if needed == 0 or minimum > needed:
        cells.wrong("bad_need", f"{minimum}/{needed}")
    try:
        starts_at, ends_at = between(
            *(read_day(cells.text("day", 20)), read_hour(cells.text("start", 10))),
            read_hour(cells.text("end", 10)),
        )
    except ValueError as error:
        cells.wrong("bad_time", str(error))
        return None
    if ends_at - starts_at > timedelta(hours=MAX_HOURS):
        cells.wrong("too_many_hours")
    team = cells.words("team", NAME)
    if len(team) > needed:
        cells.wrong("team_too_large", str(len(team)))
    return Row(known.name, starts_at, ends_at, needed, minimum, team)


def _circles(people: dict[str, Volunteer]) -> None:
    """Whoever names somebody is with them, and with their friends."""
    leader = {name: name for name in people}

    def find(name: str) -> str:
        while leader[name] != name:
            name = leader[name]
        return name

    for name, person in people.items():
        for friend in person.friends:
            leader[find(key(friend))] = find(name)
    for name, person in people.items():
        together = [one for one in people if find(one) == find(name)]
        person.circle = find(name) if len(together) > 1 else ""


def read_sheets(people_text: str, shifts_text: str) -> Sheets:
    """Both sheets, that name each other. Raises a SheetError with every problem found."""
    problems: list[Problem] = []
    people: dict[str, Volunteer] = {}
    lines: list[tuple[Cells, Volunteer]] = []
    for cells in _lines("people", people_text, PEOPLE_COLUMNS, problems):
        person = _volunteer(cells)
        if key(person.name) in people:
            cells.wrong("name_twice", person.name)
        people[key(person.name)] = person
        lines.append((cells, person))
        if len(lines) > MAX_PEOPLE:
            cells.wrong("too_many_lines", str(MAX_PEOPLE))
            break
    posts: dict[str, Post] = {}
    shifts: list[Row] = []

    def known[T](
        cells: Cells, names: list[str], among: dict[str, T], name: Callable[[T], str]
    ) -> list[str]:
        """The names as they are written where they are defined."""
        for one in names:
            if key(one) not in among:
                cells.wrong("unknown_name", one)
        return [name(among[key(one)]) for one in names if key(one) in among]

    for cells in _lines("shifts", shifts_text, SHIFT_COLUMNS, problems):
        if row := _shift(cells, posts):
            row.team = known(cells, row.team, people, lambda one: one.name)
            shifts.append(row)
        if len(shifts) > MAX_SHIFTS or len(posts) > MAX_POSTS:
            cells.wrong("too_many_lines", f"{MAX_SHIFTS}/{MAX_POSTS}")
            break
    for cells, person in lines:
        person.friends = known(cells, person.friends, people, lambda one: one.name)
        person.wishes = known(cells, person.wishes, posts, lambda one: one.name)
        person.refuses = known(cells, person.refuses, posts, lambda one: one.name)
    if not people:
        problems.append(Problem("people", 1, "empty"))
    if not shifts:
        problems.append(Problem("shifts", 1, "empty"))
    elif max(one.ends_at for one in shifts) - min(
        one.starts_at for one in shifts
    ) > timedelta(days=MAX_DAYS):
        problems.append(Problem("shifts", 1, "too_many_days", str(MAX_DAYS)))
    if problems:
        raise SheetError(problems)
    _circles(people)
    for cells, person in lines:
        circle = [one for one in people.values() if one.circle == person.circle]
        if person.circle and len(circle) > MAX_CIRCLE:
            cells.wrong("too_many_friends", person.name)
    if problems:
        raise SheetError(problems)
    return Sheets(list(people.values()), list(posts.values()), shifts)

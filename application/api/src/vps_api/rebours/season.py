# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The plantings in the beds, then what the season makes of them.

A quarter of bed only holds one planting. When there is no room, two plantings are booked on the
same quarter, and it is said. The second one waits, and what waits too long is not planted: the
same rule makes the plan and the season.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from vps_api.rebours.backward import QUARTERS, Planting


@dataclass(frozen=True)
class Room:
    """The quarters where a planting may go: outside, or in the tunnels that come after."""

    first: int
    count: int


@dataclass(frozen=True)
class Loss:
    week: int
    percent: int


@dataclass(frozen=True)
class Booking:
    """One quarter of bed held by one planting."""

    planting: Planting
    quarter: int
    # The week that the grower aims at, then the one when the bed is really there.
    wanted: int
    start: int
    # The last week in the bed.
    free: int
    # "ok", "lost" when nothing is left, "too_late" when the season forbids it by then,
    # "no_room" when the bed is never free long enough.
    state: str
    # The key of the planting that was still there.
    by: str | None

    @property
    def is_planted(self) -> bool:
        return self.state in ("ok", "lost")

    @property
    def shift(self) -> int:
        return self.start - self.planting.plant

    @property
    def ready(self) -> int:
        return self.planting.ready + self.shift

    @property
    def until(self) -> int:
        return self.planting.until + self.shift

    @property
    def holds_the_bed(self) -> bool:
        return self.is_planted and self.start <= self.free


Stay = tuple[int, int]


@dataclass
class Quarter:
    """A quarter of bed, and what it holds so far."""

    number: int
    bookings: list[Booking] = field(default_factory=list)

    @property
    def stays(self) -> list[Stay]:
        return [(one.start, one.free) for one in self.bookings if one.holds_the_bed]


# A quarter given to a planting, and whether somebody else was already there.
Seat = tuple[int, bool]


def _hole(stays: Iterable[Stay], first: int, length: int, latest: int) -> int | None:
    """The first week, from the one that is wanted, when the quarter is free long enough."""
    start = first
    for begin, end in sorted(stays):
        if begin < start + length and end >= start:
            start = end + 1
    return start if start <= max(latest, first) else None


def _length(planting: Planting) -> int:
    return planting.free - planting.plant + 1


def place(
    plantings: Iterable[Planting],
    rooms: Mapping[str, Room],
    pins: Mapping[str, int],
    taken: dict[int, list[Stay]],
) -> dict[str, list[Seat]]:
    """The quarters of each planting; rooms are by vegetable, pins are the chosen beds.

    What the grower chose comes first. The others follow in the order of the season, each one in
    the bed where it fits best, and cut in pieces when no bed is large enough.
    """
    places: dict[str, list[Seat]] = {}
    order = sorted(
        plantings, key=lambda one: (one.key not in pins, one.plant, -one.quarters)
    )
    for planting in order:
        room = rooms[planting.line]
        wanted = min(planting.quarters, room.count)
        # When it could start on each quarter. None: not in this season.
        starts = {
            quarter: _hole(
                taken.get(quarter, ()),
                planting.plant,
                _length(planting),
                planting.latest,
            )
            for quarter in range(room.first, room.first + room.count)
        }
        pinned = room.first + (pins.get(planting.key, 0) - 1) * QUARTERS
        if planting.key in pins and pinned in starts:
            chosen = _from_bed(starts, pinned, planting.plant)[:wanted]
        else:
            chosen = _fit(starts, planting.plant, wanted)
        places[planting.key] = [
            (quarter, starts[quarter] != planting.plant) for quarter in sorted(chosen)
        ]
        for quarter in chosen:
            start = starts[quarter]
            if start is not None:
                stay = (start, start + _length(planting) - 1)
                taken.setdefault(quarter, []).append(stay)
    return places


def _from_bed(starts: Mapping[int, int | None], pinned: int, plant: int) -> list[int]:
    """The quarters of a bed, the free ones first, then the beds that follow."""
    bed = range(pinned, pinned + QUARTERS)
    first = sorted(bed, key=lambda quarter: (starts[quarter] != plant, quarter))
    after = [quarter for quarter in starts if quarter >= pinned + QUARTERS]
    return first + after + [quarter for quarter in starts if quarter < pinned]


def _fit(starts: Mapping[int, int | None], plant: int, wanted: int) -> list[int]:
    beds: dict[int, list[int]] = defaultdict(list)
    for quarter, start in starts.items():
        if start == plant:
            beds[quarter // QUARTERS].append(quarter)
    chosen: list[int] = []
    while beds and len(chosen) < wanted:
        missing = wanted - len(chosen)
        enough = [bed for bed in beds if len(beds[bed]) >= missing]
        if enough:
            # The smallest place that is large enough.
            bed = min(enough, key=lambda one: (len(beds[one]), one))
        else:
            bed = min(beds, key=lambda one: (-len(beds[one]), one))
        chosen += beds.pop(bed)[:missing]
    # No room: booked twice, where the wait is the shortest.
    busy = sorted(
        (start is None, start or 0, quarter)
        for quarter, start in starts.items()
        if start != plant
    )
    chosen += [quarter for *_, quarter in busy[: wanted - len(chosen)]]
    return chosen


def _settle(
    planting: Planting, wanted: int, start: int | None, loss: Loss | None, here: Quarter
) -> Booking:
    """What becomes of a planting on a quarter where it may start. None: never."""
    there = [one for one in here.bookings if one.start <= wanted <= one.free]
    by = there[-1].planting.key if there and start != wanted else None
    first = wanted if start is None else start
    free = first + _length(planting) - 1
    state = "ok"
    if start is None:
        state = "no_room"
    elif start > max(planting.latest, planting.plant):
        state = "too_late"
    elif loss and loss.percent == 100 and loss.week <= free:
        # The bed is free from the week of the loss, or never taken.
        state, free = "lost", max(loss.week, start) - 1
    return Booking(planting, here.number, wanted, first, free, state, by)


def book(
    plantings: Iterable[Planting],
    places: Mapping[str, list[Seat]],
    late: Mapping[str, int],
    lost: Mapping[str, Loss],
) -> list[Booking]:
    """What really happens on each quarter, one planting after the other.

    Who has a seat of its own pushes the next one when it is late. Who has none waits for a hole
    that is long enough, and pushes nobody.
    """
    quarters: dict[int, Quarter] = {}
    queue: list[tuple[bool, int, int, str, int, Planting]] = []
    for one in plantings:
        wanted = one.plant + late.get(one.key, 0)
        for number, doubled in places[one.key]:
            quarters.setdefault(number, Quarter(number))
            queue.append((doubled, wanted, one.plant, one.key, number, one))
    for doubled, wanted, _, key, number, planting in sorted(
        queue, key=lambda entry: entry[:5]
    ):
        here = quarters[number]
        stays = here.stays
        start: int | None = max([wanted, *(end + 1 for _, end in stays)])
        if doubled:
            start = _hole(stays, wanted, _length(planting), planting.latest)
        here.bookings.append(_settle(planting, wanted, start, lost.get(key), here))
    return [
        booking for number in sorted(quarters) for booking in quarters[number].bookings
    ]


def stays_of(bookings: Iterable[Booking]) -> dict[int, list[Stay]]:
    """When each quarter is taken."""
    stays: dict[int, list[Stay]] = defaultdict(list)
    for one in bookings:
        if one.holds_the_bed:
            stays[one.quarter].append((one.start, one.free))
    return stays


def harvest(
    needs: Mapping[str, Mapping[int, int]],
    bookings: Iterable[Booking],
    lost: Mapping[str, Loss],
) -> dict[str, dict[int, float]]:
    """The grams that reach the baskets, for each vegetable and each week it is promised."""
    groups: dict[str, Counter[tuple[Planting, int]]] = defaultdict(Counter)
    for booking in bookings:
        if booking.is_planted:
            groups[booking.planting.line][booking.planting, booking.shift] += 1
    return {line: _served(weeks, groups[line], lost) for line, weeks in needs.items()}


def _served(
    needs: Mapping[int, int],
    groups: Counter[tuple[Planting, int]],
    lost: Mapping[str, Loss],
) -> dict[int, float]:
    # What must be eaten first comes first.
    lots = sorted(
        ((one, shift, count) for (one, shift), count in groups.items()),
        key=lambda lot: (lot[0].until + lot[1], lot[0].plant, str(lot[0].rank)),
    )
    left = [float(one.grams * count) for one, _, count in lots]
    hurt = [False] * len(lots)
    served: dict[int, float] = {}
    for week, need in sorted(needs.items()):
        missing = float(need)
        for index, (planting, shift, _) in enumerate(lots):
            loss = lost.get(planting.key)
            if loss and not hurt[index] and loss.week <= week:
                hurt[index] = True
                left[index] *= (100 - loss.percent) / 100
            if not planting.ready + shift <= week <= planting.until + shift:
                continue
            available = left[index]
            if planting.continuous:
                # What was not picked last week is not there any more.
                available = left[index] / planting.hold
            taken = min(missing, available)
            missing -= taken
            if not planting.continuous:
                left[index] -= taken
        served[week] = need - missing
    return served

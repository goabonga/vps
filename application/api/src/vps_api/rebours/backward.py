# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""From the baskets back to the sowings: when to plant, and on how many beds.

For each vegetable, the first week that nothing covers yet asks for a planting. It is ready just
in time, unless the season forbids it: then it is planted as near as the season allows. What it
covers is taken away, and so on. A week that no planting can reach stays empty, with its reason.

The weeks are numbers here, and Mondays outside. The beds are counted in quarters.
"""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date

from vps_api.rebours.catalog import CROPS, Source, window_of
from vps_api.rebours.plan import Farm, Line

QUARTERS = 4


def week_of(day: date) -> int:
    return (day.toordinal() - 1) // 7


def monday(week: int) -> date:
    return date.fromordinal(week * 7 + 1)


@dataclass(frozen=True)
class Method:
    """How a vegetable is grown here: the catalogue, then what the grower corrected."""

    yield_grams: int
    days: int
    nursery: int
    hold: int
    store: int
    continuous: bool
    start: str
    end: str
    sources: dict[str, Source | str]

    @property
    def growth(self) -> int:
        """Whole weeks between the planting and the first harvest."""
        return -(-self.days // 7)

    @property
    def reach(self) -> int:
        """The weeks after the first harvest that can still be served."""
        return self.hold - 1 + self.store


def method_of(line: Line, farm: Farm) -> Method:
    crop = CROPS[line.crop]
    start, end = window_of(crop, farm.last_frost, farm.first_frost)
    method = Method(
        yield_grams=crop.yield_grams,
        days=crop.usual_days,
        nursery=crop.nursery,
        hold=crop.hold,
        store=crop.store,
        continuous=crop.continuous,
        start=start,
        end=end,
        sources={
            "yield_grams": crop.yield_source,
            "days": "handbook",
            "nursery": crop.nursery_source,
            "hold": "guess",
            "store": "guess",
            "start": "bulletin",
            "end": "bulletin",
        },
    )
    known = line.custom.model_dump(exclude_none=True)
    if method.continuous:
        # What is picked every week is not kept.
        known.pop("store", None)
    return replace(
        method, **known, sources={**method.sources, **dict.fromkeys(known, "grower")}
    )


@dataclass(frozen=True)
class Window:
    """The weeks of one year when a planting is safe."""

    first: int
    last: int

    def nearest(self, week: int) -> int:
        return min(max(week, self.first), self.last)


def windows(method: Method, line: Line, farm: Farm, week: int) -> Iterator[Window]:
    """The ones that may matter for a week, in order."""
    gained = farm.tunnel_weeks if line.tunnel else 0
    for year in range(monday(week).year - 2, monday(week).year + 2):
        # A window may go over the new year, as the one of the garlic.
        over = method.end < method.start
        yield Window(
            week_of(date.fromisoformat(f"{year}-{method.start}")) - gained,
            week_of(date.fromisoformat(f"{year + over}-{method.end}")) + gained,
        )


@dataclass(frozen=True)
class Planting:
    """A sowing, its place in the beds and the baskets that it is for."""

    line: str
    # Its rank among the ones of the vegetable, or the change that added it.
    rank: int | str
    plant: int
    nursery: int
    growth: int
    # The last week in the bed.
    free: int
    # The last basket that it can serve.
    until: int
    # After that week, planting it is not safe any more.
    latest: int
    quarters: int
    # Grams of a quarter of bed, over the whole harvest.
    grams: int
    hold: int
    continuous: bool
    covers: tuple[int, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.line}-{self.rank}"

    @property
    def ready(self) -> int:
        return self.plant + self.growth


@dataclass(frozen=True)
class Gap:
    """A week that no planting can reach."""

    week: int
    # "early": nothing can be ready so soon. "season": it is too late to plant for that week.
    reason: str
    # The nearest week that can be served.
    nearest: int


def needs_of(line: Line, farm: Farm) -> dict[int, int]:
    """The grams that the baskets of each week ask for."""
    first, last = week_of(line.first), week_of(line.last)
    season = range(week_of(farm.first), week_of(farm.last) + 1)
    return {
        week: line.portion * farm.baskets
        for week in range(first, last + 1, line.every)
        if week in season
    }


def grams_of_a_quarter(method: Method, farm: Farm) -> int:
    square_centimetres = farm.bed_metres * 100 * farm.bed_centimetres
    grams = method.yield_grams * (100 - farm.margin) * square_centimetres
    return max(1, grams // (QUARTERS * 100 * 10_000))


def quarters_for(needs: list[int], grams: int, method: Method) -> int:
    if method.continuous:
        # Each week gives its part, and only its part: the largest basket decides.
        return -(-max(needs) * method.hold // grams)
    return -(-sum(needs) // grams)


def _gap(week: int, growth: int, reach: int, around: list[Window]) -> Gap:
    ready = [window.first + growth for window in around]
    ends = [window.last + growth + reach for window in around]
    ahead = min((one for one in ready if one > week), default=week + 999)
    behind = max((one for one in ends if one < week), default=week - 999)
    if ahead - week <= week - behind:
        return Gap(week, "early", ahead)
    return Gap(week, "season", behind)


def plantings_of(line: Line, farm: Farm) -> tuple[list[Planting], list[Gap]]:
    """What to plant for a vegetable of the promise, and the weeks that cannot be kept."""
    method = method_of(line, farm)
    needs = needs_of(line, farm)
    grams = grams_of_a_quarter(method, farm)
    plantings: list[Planting] = []
    gaps: list[Gap] = []
    covered = -1
    for week in needs:
        if week <= covered:
            continue
        ideal = week - method.growth
        around = list(windows(method, line, farm, week))
        chosen: tuple[int, Window] | None = None
        for window in around:
            plant = window.nearest(ideal)
            ready = plant + method.growth
            if ready <= week <= ready + method.reach:
                # The windows are in order: the last one is the freshest.
                chosen = plant, window
        if chosen is None:
            gaps.append(_gap(week, method.growth, method.reach, around))
            continue
        plant, window = chosen
        ready = plant + method.growth
        covered = ready + method.reach
        covers = tuple(one for one in needs if week <= one <= covered)
        plantings.append(
            Planting(
                line=line.id,
                rank=len(plantings) + 1,
                plant=plant,
                nursery=method.nursery,
                growth=method.growth,
                # Nothing is left to pick after the last basket.
                free=min(ready + method.hold - 1, covers[-1]),
                until=covered,
                latest=window.last,
                quarters=quarters_for([needs[one] for one in covers], grams, method),
                grams=grams,
                hold=method.hold,
                continuous=method.continuous,
                covers=covers,
            )
        )
    return plantings, gaps


def next_window(method: Method, line: Line, farm: Farm, week: int) -> Window | None:
    """The one that is open, or that opens within a year."""
    return next(
        (one for one in windows(method, line, farm, week) if one.last >= week), None
    )


def added_planting(
    line: Line, farm: Farm, plant: int, quarters: int, rank: int
) -> Planting:
    """A planting that the promise did not ask for."""
    method = method_of(line, farm)
    ready = plant + method.growth
    window = next_window(method, line, farm, plant)
    last_need = max(needs_of(line, farm), default=ready)
    return Planting(
        line=line.id,
        rank=f"s{rank}",
        plant=plant,
        nursery=method.nursery,
        growth=method.growth,
        free=max(ready, min(ready + method.hold - 1, last_need)),
        until=ready + method.reach,
        latest=window.last if window else plant,
        quarters=quarters,
        grams=grams_of_a_quarter(method, farm),
        hold=method.hold,
        continuous=method.continuous,
    )

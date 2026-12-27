# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The vegetables, and what is assumed of each one until the grower corrects it.

No value here is a promise. Each one says where it comes from:

- "eurostat": the crop statistics of France, 2020 to 2024, dataset apro_cpsh1: the harvest of
  the five years divided by their area. Reuse is authorised when the source is acknowledged.
  They are the averages of whole fields, often mechanised, and not of market gardens.
- "handbook": Agriculture Handbook 323 of the USDA (1967), table 6: the days between planting
  in the garden and maturity, and a few yields. It is about the Tropics. Public domain.
- "bulletin": Home and Garden Bulletin 202 of the USDA (1972, revised in 1985): the dates that
  are safe for planting (tables 4 and 5), and the weeks that some plants need before.
  Public domain.
- "guess": nobody published it under a licence that allows this use. It is the first thing to
  correct.
"""

from dataclasses import dataclass
from typing import Literal

Source = Literal["eurostat", "handbook", "bulletin", "guess"]
Day = tuple[int, int]

# The columns of the tables 4 and 5 that are kept: the average last and first frosts.
LAST_FROSTS = ("04-10", "04-20", "04-30", "05-10")
FIRST_FROSTS = ("10-10", "10-20", "10-30", "11-10")


@dataclass(frozen=True)
class Crop:
    id: str
    # Grams for each square metre of bed, over the whole harvest.
    yield_grams: int
    yield_source: Source
    # From the planting in the bed, or the sowing in place, to the first harvest.
    days: tuple[int, int]
    # Weeks as young plants, elsewhere than in the bed. 0: sown or set in place.
    nursery: int
    nursery_source: Source
    # Weeks during which a planting can be picked, then kept once picked.
    hold: int
    store: int
    # Whether it gives a little each week, or waits to be picked once.
    continuous: bool
    # Grams in a basket.
    portion: int
    # The first safe day for each of LAST_FROSTS, and the last one for each of FIRST_FROSTS.
    starts: tuple[Day, Day, Day, Day]
    ends: tuple[Day, Day, Day, Day]
    # The bulletin only gives spring dates: the last one follows the last frost.
    spring_only: bool = False

    @property
    def usual_days(self) -> int:
        """The middle of the range that the handbook gives."""
        return (self.days[0] + self.days[1] + 1) // 2


_CROPS = (
    Crop(
        *("aubergine", 3060, "eurostat", (89, 132), 8, "bulletin", 8, 0, True, 400),
        starts=((5, 1), (5, 10), (5, 15), (5, 20)),
        ends=((6, 15), (7, 1), (7, 1), (7, 15)),
    ),
    Crop(
        *("bean", 1190, "eurostat", (42, 56), 0, "bulletin", 3, 0, True, 400),
        starts=((4, 10), (4, 25), (5, 10), (5, 10)),
        ends=((7, 20), (8, 1), (8, 15), (9, 1)),
    ),
    Crop(
        *("beetroot", 4000, "eurostat", (65, 100), 0, "bulletin", 6, 8, False, 500),
        starts=((3, 10), (3, 20), (4, 1), (4, 15)),
        ends=((7, 25), (8, 5), (9, 1), (10, 1)),
    ),
    Crop(
        *("cabbage", 7510, "eurostat", (70, 100), 5, "bulletin", 4, 4, False, 900),
        starts=((3, 1), (3, 10), (3, 15), (4, 1)),
        ends=((7, 15), (7, 20), (9, 1), (9, 15)),
    ),
    Crop(
        *("carrot", 4260, "eurostat", (74, 108), 0, "bulletin", 6, 4, False, 500),
        starts=((3, 10), (4, 1), (4, 10), (4, 20)),
        ends=((7, 20), (8, 1), (8, 15), (9, 1)),
    ),
    Crop(
        *("cauliflower", 1500, "eurostat", (56, 118), 5, "bulletin", 2, 0, False, 800),
        starts=((3, 1), (3, 15), (4, 10), (4, 15)),
        ends=((7, 25), (8, 5), (8, 15), (9, 1)),
    ),
    Crop(
        *("celeriac", 3380, "eurostat", (110, 150), 10, "bulletin", 4, 12, False, 600),
        starts=((4, 1), (4, 10), (4, 15), (4, 20)),
        ends=((7, 15), (8, 1), (8, 15), (8, 15)),
    ),
    Crop(
        *("chard", 3010, "handbook", (60, 75), 0, "bulletin", 10, 0, True, 500),
        starts=((3, 15), (4, 1), (4, 15), (4, 20)),
        ends=((7, 20), (8, 1), (9, 10), (9, 15)),
    ),
    Crop(
        *("courgette", 3750, "eurostat", (47, 89), 0, "bulletin", 8, 0, True, 600),
        starts=((4, 20), (5, 1), (5, 1), (5, 10)),
        ends=((7, 15), (7, 20), (8, 1), (8, 10)),
    ),
    Crop(
        *("cucumber", 3210, "eurostat", (56, 65), 0, "bulletin", 8, 0, True, 400),
        starts=((4, 20), (5, 1), (5, 15), (5, 20)),
        ends=((7, 1), (7, 15), (8, 1), (8, 15)),
    ),
    Crop(
        *("kale", 2600, "handbook", (52, 91), 0, "bulletin", 10, 0, True, 300),
        starts=((3, 10), (3, 20), (4, 1), (4, 10)),
        ends=((8, 1), (8, 15), (9, 1), (9, 15)),
    ),
    Crop(
        *("leek", 3000, "eurostat", (132, 160), 0, "bulletin", 12, 0, False, 600),
        starts=((3, 1), (3, 15), (4, 1), (4, 15)),
        ends=((4, 1), (4, 15), (5, 1), (5, 15)),
        spring_only=True,
    ),
    Crop(
        *("lettuce", 2370, "eurostat", (46, 70), 6, "bulletin", 2, 0, False, 300),
        starts=((3, 10), (3, 20), (4, 1), (4, 15)),
        ends=((8, 15), (8, 30), (9, 15), (10, 15)),
    ),
    Crop(
        *("onion", 4090, "eurostat", (120, 120), 0, "bulletin", 2, 20, False, 300),
        starts=((3, 1), (3, 10), (3, 10), (4, 10)),
        ends=((4, 1), (4, 1), (4, 10), (5, 1)),
        spring_only=True,
    ),
    Crop(
        *("pepper", 1930, "eurostat", (96, 112), 7, "bulletin", 8, 0, True, 300),
        starts=((5, 1), (5, 10), (5, 15), (5, 20)),
        ends=((7, 1), (7, 10), (7, 20), (8, 1)),
    ),
    Crop(
        *("potato", 4120, "eurostat", (75, 100), 0, "bulletin", 2, 20, False, 1000),
        starts=((3, 10), (3, 15), (3, 20), (4, 1)),
        ends=((6, 15), (7, 15), (8, 10), (8, 20)),
    ),
    Crop(
        *("radish", 1320, "eurostat", (23, 30), 0, "bulletin", 2, 0, False, 200),
        starts=((3, 1), (3, 10), (3, 20), (4, 1)),
        ends=((9, 15), (10, 1), (10, 15), (11, 15)),
    ),
    Crop(
        *("squash", 2620, "eurostat", (112, 112), 0, "bulletin", 2, 16, False, 1200),
        starts=((4, 20), (5, 1), (5, 1), (5, 10)),
        ends=((7, 1), (7, 1), (7, 10), (7, 20)),
    ),
    Crop(
        *("tomato", 5280, "eurostat", (54, 90), 6, "bulletin", 10, 0, True, 800),
        starts=((4, 20), (5, 5), (5, 10), (5, 15)),
        ends=((6, 20), (7, 1), (7, 1), (7, 15)),
    ),
    Crop(
        *("turnip", 1200, "handbook", (70, 75), 0, "bulletin", 4, 4, False, 500),
        starts=((3, 1), (3, 10), (3, 20), (4, 1)),
        ends=((8, 1), (8, 15), (9, 15), (10, 15)),
    ),
)

CROPS = {crop.id: crop for crop in _CROPS}


def window_of(crop: Crop, last_frost: str, first_frost: str) -> tuple[str, str]:
    """The first and the last safe day for planting outside, as MM-DD."""
    spring = LAST_FROSTS.index(last_frost)
    autumn = spring if crop.spring_only else FIRST_FROSTS.index(first_frost)
    start, end = crop.starts[spring], crop.ends[autumn]
    return f"{start[0]:02}-{start[1]:02}", f"{end[0]:02}-{end[1]:02}"

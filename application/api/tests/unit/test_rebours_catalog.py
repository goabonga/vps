# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the assumptions: whole, plausible, and with a source."""

import pytest

from vps_api.rebours.catalog import (
    CROPS,
    FIRST_FROSTS,
    LAST_FROSTS,
    Crop,
    window_of,
)

crops = pytest.mark.parametrize("crop", CROPS.values(), ids=list(CROPS))


@crops
def test_the_values_are_plausible(crop: Crop) -> None:
    assert 500 <= crop.yield_grams <= 10_000
    assert 20 <= crop.days[0] <= crop.usual_days <= crop.days[1] <= 200
    assert crop.hold >= 1
    # What gives every week is eaten fresh.
    assert not (crop.continuous and crop.store)


@crops
@pytest.mark.parametrize("last_frost", LAST_FROSTS)
@pytest.mark.parametrize("first_frost", FIRST_FROSTS)
def test_every_climate_has_a_window(
    crop: Crop, last_frost: str, first_frost: str
) -> None:
    start, end = window_of(crop, last_frost, first_frost)

    assert "01-01" < start < end < "12-31"


@crops
def test_a_later_spring_never_plants_earlier(crop: Crop) -> None:
    assert list(crop.starts) == sorted(crop.starts)
    assert list(crop.ends) == sorted(crop.ends)


def test_the_dates_are_the_ones_of_the_bulletin() -> None:
    """Two lines, read again in the tables 4 and 5."""
    assert window_of(CROPS["carrot"], "04-20", "10-20") == ("04-01", "08-01")
    # The leek only has spring dates: the first frost changes nothing.
    assert window_of(CROPS["leek"], "04-20", "11-10") == ("03-15", "04-15")

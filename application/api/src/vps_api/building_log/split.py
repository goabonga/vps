# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Shares an amount between lots, to the exact cent.

Everything is an integer: cents and shares. The rule, which the page also tells:

1. each lot owes amount x share / sum of the shares, of which only the whole cents are kept;
2. the few cents left go one by one to the lots that lost the largest fraction of a cent;
3. between equal fractions, the lot that comes first in the list of the building is served first.

The parts always add up to the amount, no part is a whole cent away from the exact value, and
a lot without a share owes nothing. A refund is shared as the expense that it cancels.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    """What a lot owes. The exact value is (|cents before the extra| + remainder / total)."""

    share: int
    cents: int
    # The fraction of a cent that was cut, over the sum of the shares.
    remainder: int
    # Whether the lot took one of the cents left.
    extra: bool


def split(amount: int, shares: Sequence[int]) -> list[Part]:
    """The part of each lot, in the order of the shares."""
    total = sum(shares)
    if total <= 0 or min(shares) < 0:
        raise ValueError(
            "the shares must be positive, and one of them at least not zero"
        )
    sign = -1 if amount < 0 else 1
    cut = [divmod(abs(amount) * share, total) for share in shares]
    left = abs(amount) - sum(cents for cents, _ in cut)
    # The sort is stable: equal remainders stay in the order of the lots.
    ranked = sorted(range(len(cut)), key=lambda index: -cut[index][1])
    served = set(ranked[:left])
    return [
        Part(share, sign * (cents + (index in served)), remainder, index in served)
        for index, (share, (cents, remainder)) in enumerate(
            zip(shares, cut, strict=True)
        )
    ]

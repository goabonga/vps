# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The Merkle tree of RFC 6962 (Certificate Transparency), over stored hashes.

Only the hashes of the leaves and of the full subtrees of 256, 256 x 256... leaves are
stored, as https://c2sp.org/tlog-tiles serves them: the others are computed from them.
"""

from collections.abc import Callable, Sequence
from hashlib import sha256

# Leaves, or subtrees, under a stored hash: 2 ** HEIGHT.
HEIGHT = 8
WIDTH = 2**HEIGHT

# Hashes of a level, from a position (included) to another (excluded). Level 0 holds the
# leaves, and a hash of level n covers 256 ** n of them.
Read = Callable[[int, int, int], Sequence[bytes]]


def leaf_hash(entry: bytes) -> bytes:
    return sha256(b"\x00" + entry).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right).digest()


def fold(hashes: Sequence[bytes]) -> bytes:
    """The root of a full tree, whose number of leaves is a power of two."""
    while len(hashes) > 1:
        hashes = [node_hash(hashes[i], hashes[i + 1]) for i in range(0, len(hashes), 2)]
    return hashes[0]


def split(size: int) -> int:
    """The largest power of two smaller than size."""
    return 1 << (size - 1).bit_length() - 1


def root(read: Read, start: int, end: int) -> bytes:
    """MTH(D[start:end]) of section 2.1."""
    size = end - start
    if size == 0:
        return sha256().digest()
    if size & (size - 1) == 0:
        level, height = divmod(size.bit_length() - 1, HEIGHT)
        first = start >> level * HEIGHT
        return fold(read(level, first, first + (1 << height)))
    middle = start + split(size)
    return node_hash(root(read, start, middle), root(read, middle, end))


def inclusion(read: Read, index: int, size: int) -> list[bytes]:
    """PATH(index, D[0:size]) of section 2.1.1: the proof that a leaf is in the tree."""
    if not 0 <= index < size:
        raise ValueError(f"no leaf {index} in a tree of {size}")
    path: list[bytes] = []
    start, end = 0, size
    while end - start > 1:
        middle = start + split(end - start)
        if index < middle:
            path.append(root(read, middle, end))
            end = middle
        else:
            path.append(root(read, start, middle))
            start = middle
    return path[::-1]

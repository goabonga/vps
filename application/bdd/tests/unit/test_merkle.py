# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the Merkle tree, with the vectors of Certificate Transparency."""

from collections.abc import Sequence
from hashlib import sha256

import pytest

from vps_bdd.merkle import WIDTH, fold, inclusion, leaf_hash, node_hash, root

# https://github.com/google/certificate-transparency/blob/master/python/ct/crypto/merkle_test.py
LEAVES = [
    bytes.fromhex(text)
    for text in (
        *("", "00", "10", "2021", "3031", "40414243", "5051525354555657"),
        "606162636465666768696a6b6c6d6e6f",
    )
]
ROOTS = {
    0: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    1: "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
    2: "fac54203e7cc696cf0dfcb42c92a1d9dbaf70ad9e621f4bd8d98662f00e3c125",
    3: "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77",
    8: "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328",
}


class Stored:
    """The hashes of a log, stored as in the database."""

    def __init__(self, entries: Sequence[bytes]) -> None:
        self.levels = [[leaf_hash(entry) for entry in entries]]
        while full := len(self.levels[-1]) // WIDTH:
            below = self.levels[-1]
            self.levels.append(
                [fold(below[i * WIDTH : (i + 1) * WIDTH]) for i in range(full)]
            )

    def read(self, level: int, start: int, end: int) -> list[bytes]:
        found = self.levels[level][start:end]
        assert len(found) == end - start
        return found


def plain(hashes: Sequence[bytes]) -> bytes:
    """The definition of the RFC, without any stored subtree."""
    if len(hashes) == 1:
        return hashes[0]
    middle = 1
    while middle * 2 < len(hashes):
        middle *= 2
    return node_hash(plain(hashes[:middle]), plain(hashes[middle:]))


def follow(leaf: bytes, index: int, size: int, path: list[bytes]) -> bytes:
    """The root that an inclusion proof leads to: RFC 9162, section 2.1.3.2."""
    last = size - 1
    result = leaf
    for hash_ in path:
        assert last > 0
        if index % 2 or index == last:
            result = node_hash(hash_, result)
            while index % 2 == 0:
                index, last = index // 2, last // 2
        else:
            result = node_hash(result, hash_)
        index, last = index // 2, last // 2
    assert last == 0
    return result


@pytest.mark.parametrize("size", ROOTS)
def test_the_roots_are_the_ones_of_certificate_transparency(size: int) -> None:
    assert root(Stored(LEAVES).read, 0, size).hex() == ROOTS[size]


@pytest.mark.parametrize("size", [255, 256, 257, 511, 512, 700, 65536, 66000])
def test_the_stored_subtrees_do_not_change_the_root(size: int) -> None:
    log = Stored([str(i).encode() for i in range(size)])

    assert root(log.read, 0, size) == plain(log.levels[0])


@pytest.mark.parametrize("size", [1, 2, 7, 256, 257, 600])
def test_each_leaf_has_a_proof(size: int) -> None:
    log = Stored([str(i).encode() for i in range(size)])
    expected = root(log.read, 0, size)

    for index in range(size):
        path = inclusion(log.read, index, size)
        assert follow(log.levels[0][index], index, size, path) == expected


@pytest.mark.parametrize("index", [-1, 3, 4])
def test_a_leaf_out_of_the_tree_has_no_proof(index: int) -> None:
    with pytest.raises(ValueError, match="no leaf"):
        inclusion(Stored(LEAVES).read, index, 3)


def test_a_leaf_cannot_pass_for_a_node() -> None:
    left, right = leaf_hash(b"a"), leaf_hash(b"b")

    assert leaf_hash(left + right) != node_hash(left, right)
    assert leaf_hash(b"") == sha256(b"\x00").digest()

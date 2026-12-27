# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=46"]
# ///
"""Checks the register without trusting the site that serves it. It shares no code with it.

    # Copies the log in a directory, or what is new in it, and checks all of it.
    uv run verify.py log copy --key KEY --from https://api.example.com/api/greffier/log
    # Checks the copy again, without any network.
    uv run verify.py log copy --key KEY
    # Checks one entry, as /api/greffier/log/entries/<position> gives it.
    uv run verify.py entry entry.json --key KEY

KEY is the public key of the log. Take it from somewhere else than the site. Keep the copy: the
next one must continue it, so nobody can rewrite the past without being seen.
"""

import argparse
import json
import sys
import urllib.request
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

WIDTH = 256
MAX_BYTES = 20_000_000


class Wrong(Exception):
    """What does not hold."""


def leaf_hash(entry: bytes) -> bytes:
    return sha256(b"\x00" + entry).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right).digest()


def tree_root(leaves: list[bytes]) -> bytes:
    """The root of RFC 6962: the full subtrees are merged as they come, then the rest."""
    stack: list[tuple[int, bytes]] = []
    for hash_ in leaves:
        height = 0
        while stack and stack[-1][0] == height:
            hash_ = node_hash(stack.pop()[1], hash_)
            height += 1
        stack.append((height, hash_))
    if not stack:
        return sha256().digest()
    root = stack.pop()[1]
    while stack:
        root = node_hash(stack.pop()[1], root)
    return root


def open_checkpoint(note: str, key: str) -> tuple[int, bytes]:
    """The size and the root of a head, once its signature is checked."""
    name, id_, encoded = key.split("+", 2)
    public = b64decode(encoded, validate=True)
    if public[:1] != b"\x01" or len(public) != 33:
        raise Wrong("the key is not an Ed25519 key of a signed note")
    if sha256(f"{name}\n".encode() + public).hexdigest()[:8] != id_:
        raise Wrong("the key was changed: its number is wrong")
    text, _, signatures = note.partition("\n\n")
    text += "\n"
    for line in signatures.splitlines():
        dash, signer, signature = line.split(" ")
        decoded = b64decode(signature, validate=True)
        if (dash, signer, decoded[:4].hex()) != ("—", name, id_):
            continue
        try:
            Ed25519PublicKey.from_public_bytes(public[1:]).verify(
                decoded[4:], text.encode()
            )
        except InvalidSignature:
            raise Wrong("the signature of the head is wrong") from None
        origin, size, root = text.splitlines()[:3]
        if origin != name:
            raise Wrong("the head is the one of another log")
        return int(size), b64decode(root, validate=True)
    raise Wrong("the head is not signed with this key")


def check_entry(answer: dict[str, object], key: str) -> str:
    """Checks the proof of an entry (https://c2sp.org/tlog-proof): RFC 9162, 2.1.3.2."""
    body, proof = str(answer["body"]), str(answer["proof"])
    head, _, note = proof.partition("\n\n")
    first, index_line, *path = head.splitlines()
    if first != "c2sp.org/tlog-proof@v1":
        raise Wrong("this is not a proof")
    size, root = open_checkpoint(note, key)
    index = int(index_line.removeprefix("index "))
    if index != answer["position"] or not 0 <= index < size:
        raise Wrong("the proof is the one of another entry")
    last, result = size - 1, leaf_hash(body.encode())
    for line in path:
        hash_ = b64decode(line, validate=True)
        if last == 0:
            raise Wrong("the proof is too long")
        if index % 2 or index == last:
            result = node_hash(hash_, result)
            while index % 2 == 0:
                index, last = index // 2, last // 2
        else:
            result = node_hash(result, hash_)
        index, last = index // 2, last // 2
    if last != 0 or result != root:
        raise Wrong("the entry is not in the signed log")
    return body


def fetch(url: str) -> bytes:
    if not url.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
        raise Wrong("the address of the log must start with https://")
    with urllib.request.urlopen(url, timeout=30) as answer:  # noqa: S310 (checked above)
        content: bytes = answer.read(MAX_BYTES)
        return content


def tile_path(number: int) -> str:
    """1234067 is x001/x234/067."""
    parts = [f"{number % 1000:03}"]
    while number := number // 1000:
        parts.append(f"x{number % 1000:03}")
    return "/".join(reversed(parts))


def unbundle(bundle: bytes) -> list[bytes]:
    """The entries of a bundle: each one comes after its length."""
    entries = []
    while bundle:
        length = int.from_bytes(bundle[:2])
        entries.append(bundle[2 : 2 + length])
        if len(entries[-1]) != length:
            raise Wrong("an answer of the log is cut")
        bundle = bundle[2 + length :]
    return entries


def download(prefix: str, entries: list[bytes], size: int) -> list[bytes]:
    """The entries of the log up to this size, after the ones that are already here."""
    entries = list(entries)
    while len(entries) < size:
        number, known = divmod(len(entries), WIDTH)
        width = min(WIDTH, size - number * WIDTH)
        suffix = "" if width == WIDTH else f".p/{width}"
        bundle = unbundle(fetch(f"{prefix}/tile/entries/{tile_path(number)}{suffix}"))
        if len(bundle) != width:
            raise Wrong("an answer of the log is cut")
        entries += bundle[known:]
    return entries


def replay(entries: list[bytes]) -> tuple[int, int, int]:
    """Follows the tags from the first entry: each entry must continue the previous ones,
    and each round must hold the hash of all the tags. Counts the rounds, the tags and the
    movements of the tags."""
    followed: set[str] = set()
    tags: dict[str, dict[str, str]] = {}
    rounds = movements = 0
    digest = ""
    for position, line in enumerate(entries):
        entry = json.loads(line)
        event = entry["event"]
        if event == "round":
            if not digest:
                lines = sorted(
                    f"{action} {tag} {commit}\n".encode()
                    for action in followed
                    for tag, commit in tags.get(action, {}).items()
                )
                digest = sha256(b"".join(lines)).hexdigest()
            if entry["state"] != digest:
                raise Wrong(f"entry {position}: the round does not hold these tags")
            rounds += 1
            continue
        digest = ""
        action = entry["action"]
        if event == "follow":
            followed.add(action)
        elif event == "unfollow":
            followed.remove(action)
        else:
            known = tags.setdefault(action, {})
            if known.pop(entry["tag"], None) != entry["before"]:
                raise Wrong(f"entry {position} does not continue the previous ones")
            if entry["after"]:
                known[entry["tag"]] = entry["after"]
            movements += event in ("moved", "deleted", "returned")
    count = sum(len(tags.get(action, {})) for action in followed)
    return rounds, count, movements


def check_log(directory: Path, key: str, prefix: str | None) -> str:
    """Checks the copy of a log, after it took what is new."""
    note_file, entries_file = directory / "checkpoint", directory / "entries.jsonl"
    entries: list[bytes] = []
    if note_file.exists():
        size, root = open_checkpoint(note_file.read_text(), key)
        entries = entries_file.read_bytes().splitlines()
        if len(entries) != size or tree_root([leaf_hash(e) for e in entries]) != root:
            raise Wrong("the copy is not the log that was signed")
    elif not prefix:
        raise Wrong(f"{directory} holds no copy: --from tells where to take it")
    if prefix:
        note = fetch(f"{prefix.rstrip('/')}/checkpoint").decode()
        size, root = open_checkpoint(note, key)
        if size < len(entries):
            raise Wrong(f"the log lost entries: it had {len(entries)}, it has {size}")
        entries = download(prefix.rstrip("/"), entries, size)
        if tree_root([leaf_hash(entry) for entry in entries]) != root:
            raise Wrong("the signed log does not continue the copy, or serves others")
        replay(entries)
        directory.mkdir(parents=True, exist_ok=True)
        entries_file.write_bytes(b"".join(entry + b"\n" for entry in entries))
        note_file.write_text(note)
    rounds, tags, movements = replay(entries)
    return (
        f"{len(entries)} entries, {rounds} rounds, {tags} tags, {movements} movements\n"
        f"root {b64encode(root).decode()}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    log = commands.add_parser("log", help="check a copy of the whole log")
    log.add_argument("path", type=Path, help="the directory of the copy")
    log.add_argument("--from", dest="prefix", help="take what is new at this address")
    entry = commands.add_parser("entry", help="check one entry and its proof")
    entry.add_argument("path", type=Path, help="the answer of the site, in a file")
    for command in (log, entry):
        command.add_argument("--key", required=True, help="the public key of the log")
    options = parser.parse_args()
    try:
        if options.command == "log":
            found = check_log(options.path, options.key, options.prefix)
        else:
            found = check_entry(json.loads(options.path.read_text()), options.key)
    except Wrong as error:
        sys.exit(f"WRONG: {error}")
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"not checked: {type(error).__name__}: {error}")
    print(f"{found}\nOK")


if __name__ == "__main__":
    main()

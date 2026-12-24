# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Downloads the files of models.txt while the image is built: python fetch.py <directory>."""

import hashlib
import sys
import urllib.request
from pathlib import Path


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for line in Path(__file__).with_name("models.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        expected, name, address = line.split()
        if not address.startswith("https://huggingface.co/"):
            raise SystemExit(f"{name}: not an address of Hugging Face")
        digest = hashlib.sha256()
        with (
            urllib.request.urlopen(address, timeout=60) as answer,  # noqa: S310
            (target / name).open("wb") as file,
        ):
            while chunk := answer.read(1 << 20):
                digest.update(chunk)
                file.write(chunk)
        if digest.hexdigest() != expected:
            raise SystemExit(f"{name}: not the content that was expected")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

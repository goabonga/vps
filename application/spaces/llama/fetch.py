# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Downloads the model of the Space while its image is built: python fetch.py <directory>

The variables of the Space name the files: spaces/publish.py writes them from the catalogue.
"""

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

HUB = os.environ.get("HUB", "https://huggingface.co")


def fetch(name: str, digest: str, target: Path) -> None:
    repository, revision = os.environ["REPOSITORY"], os.environ["REVISION"]
    address = f"{HUB}/{repository}/resolve/{revision}/{name}"
    found = hashlib.sha256()
    with (
        urllib.request.urlopen(address, timeout=60) as answer,  # noqa: S310
        target.open("wb") as file,
    ):
        while chunk := answer.read(1 << 20):
            found.update(chunk)
            file.write(chunk)
    if found.hexdigest() != digest:
        raise SystemExit("not the content that was expected")


def main(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    fetch(os.environ["FILE"], os.environ["SHA256"], directory / "model.gguf")
    if os.environ.get("PROJECTOR"):
        fetch(
            os.environ["PROJECTOR"],
            os.environ["PROJECTOR_SHA256"],
            directory / "projector.gguf",
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))

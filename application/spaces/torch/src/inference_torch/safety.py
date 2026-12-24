# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Looks at each picture before it leaves the Space, and at each one that is to be changed.

Two small models look for nudity and for people. A picture with a person is refused, whoever it
is: a model cannot tell somebody who exists from somebody who does not. They miss some, and
refuse some that are harmless.
"""

from pathlib import Path
from typing import Any

# Over these scores, a picture is refused. Low, because an error on this side costs less.
NUDITY = 0.3
PERSON = 0.35


class Refused(Exception):
    """Why a picture is refused: a code, for the gateway."""


class Checker:
    def __init__(self, models: Path, device: str) -> None:
        from transformers import pipeline

        def load(task: str, name: str) -> Any:
            return pipeline(
                task,
                model=str(models / name),
                device=device,
                trust_remote_code=False,
                model_kwargs={"use_safetensors": True},
            )

        self.nudity = load("image-classification", "nudity")
        self.people = load("object-detection", "people")

    def check(self, picture: Any) -> None:
        for one in self.nudity(picture):
            if one["label"] == "nsfw" and one["score"] >= NUDITY:
                raise Refused("sexual-content")
        for one in self.people(picture, threshold=PERSON):
            if one["label"] == "person":
                raise Refused("person")

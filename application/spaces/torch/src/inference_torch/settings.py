# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The model of this Space, from the variables that spaces/publish.py writes."""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Settings:
    task: str
    repository: str
    revision: str
    options: dict[str, Any]
    models: Path = Path("/models")

    @classmethod
    def from_environment(
        cls, environment: Mapping[str, str] = os.environ
    ) -> "Settings":
        return cls(
            environment["TASK"],
            environment["REPOSITORY"],
            environment["REVISION"],
            json.loads(environment.get("OPTIONS") or "{}"),
            Path(environment.get("MODELS", "/models")),
        )

    @property
    def model(self) -> Path:
        return self.models / "model"

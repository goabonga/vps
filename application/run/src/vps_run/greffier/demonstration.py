# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fills an empty register with invented rounds, to try the page without waiting for days.

    DATABASE_URL=... python -m vps_run.greffier.demonstration

The page says that these are not real, because of the name of the log. The worker refuses to add
real rounds after them, as they are signed with another key.
"""

import os
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha1

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.log import log_size
from vps_run.greffier.git import Reading
from vps_run.greffier.note import SigningKey
from vps_run.greffier.register import write_round

NAME = "greffier.invalid/demonstration"
HOURS = 72


def commit(text: str) -> str:
    """The number of a commit that does not exist."""
    return sha1(text.encode(), usedforsecurity=False).hexdigest()


def tags_at(hour: int) -> Iterator[tuple[str, dict[str, str], str]]:
    """The tags of each invented action after some hours, and why it is not read."""
    build = {f"v3.{minor}.0": commit(f"build {minor}") for minor in range(4)}
    build["v3"] = build["v3.3.0"]
    if hour >= 20:
        build["v3.4.0"] = build["v3"] = commit("build 4")
    if hour >= 50:
        build["v3.5.0"] = build["v3"] = commit("build 5")
    yield "example/build-action", build, ""

    # Every exact version goes to the same commit, then comes back 12 hours later.
    scan = {f"v0.{minor}.0": commit(f"scan {minor}") for minor in range(24, 36)}
    if 40 <= hour < 52:
        scan = {**dict.fromkeys(scan, commit("scan all")), "v0.35.0": scan["v0.35.0"]}
    yield "example/scan-action", scan, ""

    release = {"v1.0.0": commit("release 0"), "v1": commit("release 0")}
    if hour < 30:
        release["v1.1.0-rc.1"] = commit("release rc")
    if hour >= 30:
        release["v1.1.0"] = release["v1"] = commit("release 1")
    yield "example/release-action", release, "http 500" if hour == 60 else ""


def main() -> None:
    sessions = create_sessions(create_engine(os.environ))
    key = SigningKey.generate(NAME)
    end = datetime.now(UTC).replace(microsecond=0)
    with sessions.begin() as session:
        if log_size(session):
            sys.exit("the register is not empty: it takes no invented round")
        for hour in range(HOURS + 1):
            at = end - timedelta(hours=HOURS - hour)
            readings = [
                Reading(name, at, tags, why) for name, tags, why in tags_at(hour)
            ]
            write_round(session, readings, at, at, key)
    print(f"{HOURS + 1} invented rounds were written")


if __name__ == "__main__":
    main()

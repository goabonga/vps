# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Looks for the known faults of the Pillow that is installed here, which pip-audit skips.

    python spaces/pillow/audit.py

pip-audit finds no release 13.0.0+cve.2026.137940 on PyPI, and skips it. This asks for the faults of
13.0.0, and accepts the one that the patch corrects: the tests prove that it does.
"""

import json
import sys
import urllib.request
from typing import Any

RELEASE = "13.0.0"
CORRECTED = "CVE-2026-137940"


def asked(address: str, body: object = None) -> Any:
    data = json.dumps(body).encode() if body else None
    with urllib.request.urlopen(address, data, timeout=30) as answer:  # noqa: S310 - https
        return json.load(answer)


def faults(found: list[dict[str, Any]]) -> tuple[list[str], bool]:
    """The faults that are not corrected, and whether the corrected one is listed."""
    names = [{one["id"], *one.get("aliases", [])} for one in found]
    left = sorted(" ".join(sorted(one)) for one in names if CORRECTED not in one)
    return left, len(left) < len(names)


def main() -> int:
    body = {"version": RELEASE, "package": {"name": "pillow", "ecosystem": "PyPI"}}
    answer = asked("https://api.osv.dev/v1/query", body)
    left, listed = faults(answer.get("vulns", []))
    if not listed:
        # Without it, the answer is not the one of this release.
        print(f"{CORRECTED} is not listed for Pillow {RELEASE}: look why")
        return 1
    if left or answer.get("next_page_token"):
        print(f"Pillow {RELEASE} has other known faults: {', '.join(left)}")
        return 1
    print(f"Pillow {RELEASE}: the patch corrects {CORRECTED}, no other known fault")
    return 0


if __name__ == "__main__":
    sys.exit(main())

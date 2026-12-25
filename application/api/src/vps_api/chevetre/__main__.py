# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The command of the publisher: python -m vps_api.chevetre build|sign|check|publish."""

import argparse
import base64
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from vps_api.chevetre.package import PackageError, build, read
from vps_api.chevetre.signature import sign


def make(directory: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    package = build(directory, output)
    sha256 = hashlib.sha256(package.read_bytes()).hexdigest()
    package.with_name(f"{package.name}.sha256").write_text(
        f"{sha256}  {package.name}\n"
    )
    print(f"{package}\nsha256 {sha256}")


def check(package: Path) -> None:
    with package.open("rb") as file:
        said = read(file)
    print(
        f"{said.description.slug} {said.description.version}, {len(said.files)} files"
    )
    print(said.changelog)


def publish(package: Path, api: str) -> None:
    content = package.read_bytes()
    signature = package.with_name(f"{package.name}.sig").read_bytes()
    request = urllib.request.Request(  # noqa: S310 - the address is the one of the publisher
        f"{api.rstrip('/')}/api/chevetre/packages",
        data=content,
        method="PUT",
        headers={
            "Content-Type": "application/zip",
            "Chevetre-Sha512": hashlib.sha512(content).hexdigest(),
            "Chevetre-Signature": base64.b64encode(signature).decode(),
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        answer = json.load(response)
    done = "published" if response.status == 201 else "was already published"
    print(f"{answer['slug']} {answer['version']} {done}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m vps_api.chevetre")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("build", help="make the package of a solution")
    one.add_argument("directory", type=Path)
    one.add_argument("--output", type=Path, default=Path("dist"))
    one = commands.add_parser("sign", help="sign a package, in a file .sig beside it")
    one.add_argument("package", type=Path)
    one.add_argument(
        "--key", type=Path, required=True, help="an ed25519 key of ssh-keygen"
    )
    one = commands.add_parser("check", help="say what a package holds")
    one.add_argument("package", type=Path)
    one = commands.add_parser("publish", help="send a signed package to the catalogue")
    one.add_argument("package", type=Path)
    one.add_argument("--api", required=True, help="such as https://api.example.com")
    given = parser.parse_args()
    try:
        match given.command:
            case "build":
                make(given.directory, given.output)
            case "sign":
                print(sign(given.package, given.key))
            case "check":
                check(given.package)
            case "publish":
                publish(given.package, given.api)
    except urllib.error.HTTPError as error:
        print(f"refused ({error.code}): {error.read().decode()}", file=sys.stderr)
        return 1
    except (PackageError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

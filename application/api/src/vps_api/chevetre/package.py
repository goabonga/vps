# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The package of a version of a solution: a zip, always the same for the same sources.

The directory of a solution holds a `solution.toml`, a `CHANGELOG.md` with a section for each
version, its documentation in Markdown, and the files of the solution. A file that looks like a
secret or a state is refused, when the package is made and again when it is published.
"""

import hashlib
import json
import os
import re
import stat
import tomllib
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import IO, Any

MANIFEST = "MANIFEST.json"
DESCRIPTION = "solution.toml"
CHANGELOG = "CHANGELOG.md"

MAX_FILES = 2_000
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_BYTES = 20 * 1024 * 1024
MAX_DOCS = 40

SLUG = re.compile(r"[a-z][a-z0-9-]{1,38}[a-z0-9]")
NUMBER = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})")
# Names that every system can write, and that cannot leave their directory.
PATH = re.compile(r"(?!.*(?:^|/)\.\.?(?:/|$))[\w.@+-]+(?:/[\w.@+-]+)*", re.ASCII)

FORBIDDEN_NAMES = re.compile(
    r"""
    \.env(\..+)? | .+\.env | \.envrc | \.netrc | \.pgpass | \.npmrc | \.pypirc
    | \.git | \.terraform | \.terragrunt-cache | \.vagrant | \.venv | \.ansible
    | __pycache__ | node_modules | \.DS_Store
    | .*\.tfstate(\..*)? | .*\.tfplan | .*\.auto\.tfvars(\.json)? | terraform\.tfvars(\.json)?
    | id_(rsa|dsa|ecdsa|ed25519)(\..+)? | .*\.(pem|key|p12|pfx|jks|keystore|kdbx|ovpn|retry|pyc)
    | \.?vault[-_.]?pass(word)?(\..+)? | (kube|talos)config | credentials(\.(json|csv|ya?ml))?
    """,
    re.VERBOSE | re.IGNORECASE,
)
# An example is meant to be read.
ALLOWED_NAMES = re.compile(r".*\.(example|sample|dist)", re.IGNORECASE)

FORBIDDEN_CONTENTS = {
    "a private key": re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    "an Ansible vault": re.compile(rb"\$ANSIBLE_VAULT;"),
    "a key of AWS": re.compile(rb"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "a token of GitHub": re.compile(rb"\b(gh[pousr]_|github_pat_)\w{30,}"),
    "a token of GitLab": re.compile(rb"\bglpat-[\w-]{20,}"),
    "a key of Stripe": re.compile(rb"\b((sk|rk)_(live|test)|whsec)_\w{16,}"),
    "a token of Slack": re.compile(rb"\bxox[abprs]-[\w-]{10,}"),
    "a token of Vault": re.compile(rb"\bhv[sb]\.[\w-]{20,}"),
    "a Terraform state": re.compile(rb'"terraform_version"\s*:'),
    "a signed token": re.compile(rb"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
}


class PackageError(ValueError):
    """What is wrong with a solution or a package, one problem per line."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Doc:
    slug: str
    title: str
    text: str


@dataclass(frozen=True)
class Description:
    """What solution.toml says."""

    slug: str
    version: str
    title: str
    summary: str
    license: str
    contents: list[str]
    requirements: list[str]
    docs: list[str]
    free: bool = False


@dataclass(frozen=True)
class Package:
    """What a package says once it was checked."""

    description: Description
    changelog: str
    docs: list[Doc]
    files: list[str]

    @property
    def numbers(self) -> tuple[int, int, int]:
        major, minor, patch = self.description.version.split(".")
        return int(major), int(minor), int(patch)


def describe(data: dict[str, Any]) -> Description:
    """Checks the type and the size of each field."""
    problems = []
    texts = {"title": 80, "summary": 400, "license": 80}
    lists = {"contents": 20, "requirements": 20, "docs": MAX_DOCS}
    known = {"slug", "version", "free", *texts, *lists}
    problems += [f"{key}: unknown" for key in data if key not in known]
    for key, pattern in (("slug", SLUG), ("version", NUMBER)):
        value = data.get(key)
        if not isinstance(value, str) or not pattern.fullmatch(value):
            problems.append(f"{key}: {pattern.pattern}")
    for key, longest in texts.items():
        value = data.get(key)
        if not is_text(value, longest):
            problems.append(f"{key}: a text of 1 to {longest} characters")
    for key, most in lists.items():
        value = data.get(key)
        if (
            not isinstance(value, list)
            or not 1 <= len(value) <= most
            or not all(is_text(one, 200) for one in value)
        ):
            problems.append(f"{key}: 1 to {most} texts of at most 200 characters")
    if not isinstance(data.get("free", False), bool):
        problems.append("free: true or false")
    if problems:
        raise PackageError(problems)
    return Description(**data)


def is_text(value: object, longest: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value.strip()) <= longest
        and value.isprintable()
    )


def problems_of(path: str, content: bytes) -> list[str]:
    """Why a file cannot be in a package."""
    problems = []
    if not PATH.fullmatch(path):
        problems.append(f"{path!r}: only letters without accent, digits and -_.@+")
    for name in path.split("/"):
        if FORBIDDEN_NAMES.fullmatch(name) and not ALLOWED_NAMES.fullmatch(name):
            problems.append(f"{path}: {name} may hold a secret or a state")
    if len(content) > MAX_FILE_BYTES:
        problems.append(f"{path}: more than {MAX_FILE_BYTES} bytes")
    problems += [
        # Never what was found: this ends in a log.
        f"{path}: looks like it holds {what}"
        for what, pattern in FORBIDDEN_CONTENTS.items()
        if pattern.search(content)
    ]
    return problems


def changes_of(changelog: str, version: str) -> str:
    """The section of a version: from its title, `## 1.2.0 - 2026-12-24`, to the next one."""
    title = re.compile(rf"^## \[?v?{re.escape(version)}\]?(\s.*)?$", re.MULTILINE)
    found = title.search(changelog)
    if not found:
        return ""
    following = re.search(r"^## ", changelog[found.end() :], re.MULTILINE)
    end = found.end() + following.start() if following else len(changelog)
    return changelog[found.end() : end].strip()


def examine(description: Description, contents: dict[str, bytes]) -> Package:
    """Checks the files of a solution, and reads the ones that the page shows."""
    problems = []
    for path, content in contents.items():
        problems += problems_of(path, content)
    if len(contents) > MAX_FILES:
        problems.append(f"more than {MAX_FILES} files")
    if sum(map(len, contents.values())) > MAX_BYTES:
        problems.append(f"more than {MAX_BYTES} bytes")
    lowered = [path.lower() for path in contents]
    if len(set(lowered)) < len(lowered):
        problems.append("two names only differ by their case")

    def text_of(path: str) -> str:
        try:
            text = contents[path].decode()
        except KeyError:
            problems.append(f"{path}: missing")
        except UnicodeDecodeError:
            problems.append(f"{path}: not in UTF-8")
        else:
            if "\0" in text:
                problems.append(f"{path}: holds a null character")
            return text
        return ""

    changelog = changes_of(text_of(CHANGELOG), description.version)
    if not changelog:
        problems.append(f"{CHANGELOG}: says nothing under ## {description.version}")
    docs = []
    for path in description.docs:
        text = text_of(path)
        title = re.match(r"# (.+)", text)
        slug = path.rpartition("/")[2].removesuffix(".md")
        if not path.endswith(".md") or not SLUG.fullmatch(slug):
            problems.append(f"{path}: a name such as docs/first-steps.md is needed")
        if not title:
            problems.append(f"{path}: must start with a title, `# ...`")
        docs.append(Doc(slug, title[1].strip() if title else "", text))
    if len({doc.slug for doc in docs}) < len(docs):
        problems.append("docs: two pages have the same name")
    if problems:
        raise PackageError(problems)
    return Package(description, changelog, docs, sorted(contents))


def read_directory(
    directory: Path,
) -> tuple[Description, dict[str, tuple[bytes, bool]]]:
    """The files of a solution, and whether each one is executable."""
    contents: dict[str, tuple[bytes, bool]] = {}
    problems = []
    for folder, folders, names in os.walk(directory):
        for name in [*folders, *names]:
            path = Path(folder, name)
            relative = path.relative_to(directory).as_posix()
            if path.is_symlink():
                problems.append(
                    f"{relative}: a link, which another system may not have"
                )
            elif path.is_dir():
                if FORBIDDEN_NAMES.fullmatch(name):
                    folders.remove(name)
                    problems.append(f"{relative}/ does not belong in a package")
            elif not path.is_file():
                problems.append(f"{relative}: not a file")
            elif path.stat().st_size > MAX_FILE_BYTES:
                problems.append(f"{relative}: more than {MAX_FILE_BYTES} bytes")
            else:
                executable = bool(path.stat().st_mode & stat.S_IXUSR)
                contents[relative] = path.read_bytes(), executable
    if MANIFEST in contents:
        problems.append(f"{MANIFEST}: this name is taken by the one of the package")
    if problems:
        raise PackageError(problems)
    try:
        text, _ = contents.pop(DESCRIPTION)
        data = tomllib.loads(text.decode())
    except KeyError as error:
        raise PackageError([f"{DESCRIPTION}: missing"]) from error
    except ValueError as error:
        raise PackageError([f"{DESCRIPTION}: {error}"]) from error
    return describe(data), contents


def build(directory: Path, output: Path) -> Path:
    """Writes the package of a directory in another one, and gives its path."""
    description, contents = read_directory(directory)
    examine(description, {path: content for path, (content, _) in contents.items()})
    manifest = {
        "format": 1,
        **asdict(description),
        "files": {
            path: hashlib.sha256(content).hexdigest()
            for path, (content, _) in sorted(contents.items())
        },
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    root = f"{description.slug}-{description.version}"
    package = output / f"{root}.zip"
    # Not compressed: two versions of zlib do not compress to the same bytes.
    with zipfile.ZipFile(package, "w", zipfile.ZIP_STORED) as archive:
        entries = {**contents, MANIFEST: (text.encode(), False)}
        for path, (content, executable) in sorted(entries.items()):
            # The first date that a zip can write, and the same rights everywhere.
            entry = zipfile.ZipInfo(f"{root}/{path}", (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if executable else 0o100644) << 16
            archive.writestr(entry, content)
    with package.open("rb") as file:
        read(file)
    return package


def read(file: IO[bytes]) -> Package:
    """Checks a package from beginning to end. Nothing is ever extracted."""
    try:
        with zipfile.ZipFile(file) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES + 1:
                raise PackageError([f"more than {MAX_FILES} files"])
            if sum(entry.file_size for entry in entries) > 2 * MAX_BYTES:
                raise PackageError([f"more than {MAX_BYTES} bytes"])
            if any(
                entry.compress_type != zipfile.ZIP_STORED or entry.is_dir()
                for entry in entries
            ):
                raise PackageError(["not made by the build command"])
            contents = {entry.filename: archive.read(entry) for entry in entries}
            if len(contents) < len(entries):
                raise PackageError(["two files have the same name"])
        return check(contents)
    except PackageError:
        raise
    except (
        zipfile.BadZipFile,
        ValueError,
        KeyError,
        TypeError,
        EOFError,
        NotImplementedError,
        RuntimeError,
        RecursionError,
    ) as error:
        raise PackageError(["not a package"]) from error


def check(entries: dict[str, bytes]) -> Package:
    (manifest_path,) = (
        path
        for path in entries
        if path.count("/") == 1 and path.endswith(f"/{MANIFEST}")
    )
    manifest = json.loads(entries[manifest_path])
    if manifest.pop("format") != 1:
        raise PackageError(["a format that is not known"])
    files = manifest.pop("files")
    description = describe(manifest)
    root = f"{description.slug}-{description.version}/"
    if not all(path.startswith(root) for path in entries):
        raise PackageError([f"every file must be in {root}"])
    contents = {
        path.removeprefix(root): content
        for path, content in entries.items()
        if path != manifest_path
    }
    sums = {path: hashlib.sha256(text).hexdigest() for path, text in contents.items()}
    if files != sums:
        raise PackageError([f"{MANIFEST} does not say what the package holds"])
    return examine(description, contents)

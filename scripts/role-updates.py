#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Proposes the new releases of the programs that the roles download.

Nothing is listed here: a role says where its program comes from, in a comment right before the
two variables that pin it, <name>_version or <name>_url, then <name>_checksum:

  # Updates:
  #   releases: k3s-io/k3s           the project on GitHub that publishes it
  #   series: minor                  what is proposed apart, one step at a time: minor or major
  #   checksums: sha256sum.txt       the file of the publisher that holds the SHA-256: its address,
  #                                  or its name when it is next to the program
  #   signature: none                the address of the signature of this file, or none
  #   keys: https://...              with a signature: the public keys of the publisher
  #   signer: 0123...                with a signature: the fingerprint of a key that may sign, once
  #                                  for each key
  #   channel: https://...#stable    when the publisher has one: nothing newer is proposed

{file} is the name of the program, {version} its version. The command check fails when a role
pins a download without this comment.

What a new release publishes is only data here: nothing that is downloaded is run.

Usage:
  scripts/role-updates.py check
    Names what the roles download.
  scripts/role-updates.py find [--days 7] [--owner NAME]
    Prints in JSON the updates to propose, once their programs are downloaded and compared: the
    releases of some days and more. With who opens the issues, it leaves out the refused ones.
  scripts/role-updates.py apply
    Writes the update of $UPDATE in the files.
  scripts/role-updates.py publish [--dry-run] [--owner NAME]
    Writes the issues and the pull requests of $UPDATES, with the results of the jobs of this
    run, or only prints them.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import updates

ROOT = Path(__file__).resolve().parent.parent
KIND = "role"
LARGEST = 500_000_000

PIN = re.compile(
    r"^# Updates:\n(?P<source>(?:#   .+\n)+)"
    r"(?P<name>[a-z0-9_]+)_(?P<what>version|url): (?P<value>\S+)\n(?P=name)_checksum: (?P<checksum>[0-9a-f]{64})$",
    re.MULTILINE,
)
# What pins a download: a digest, the version of a program, or an address that holds one.
PINNED = re.compile(
    r"\b[0-9a-f]{40,128}\b"
    r"|^\w+_version: *[\"']?v?\d[^\s\"']*"
    r"|https://[^\s\"'/]+/[^\s\"']*?(?:\d+\.\d+|/latest\b)[^\s\"']*",
    re.MULTILINE,
)
VERSION = re.compile(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:\+[a-z]+[0-9]?[a-z]+(\d{1,6}))?", re.ASCII)
SERIES = {"major": 1, "minor": 2}

# What a person must know before the merge of the update of a role.
WARNINGS = {
    "k3s": """\
> [!WARNING]
> Applying it restarts k3s on the only node: its API and its controllers stop meanwhile. {silence}
> The containers keep running. **Kubernetes does not support going back to an earlier minor**:
> check the last copies of PostgreSQL and OpenBao first. **Nothing else in the cluster has a backup.**

Not tested: the real server, its load, the time that its API takes to return there, and an upgrade
of its data. The ci of the pull request also runs every component of `kubernetes/` on this release.
""",
    "cilium": """\
Helm only installs Cilium in a cluster that does not have it: nothing changes on the running server.
The tests install a new cluster with it.
""",
}
DEPLOYMENT = """\
## After the merge

The commit releases the collection, and pins it for production. The workflow `ansible-plan` then
opens a deployment pull request with what would change on the server. Nothing is applied before it
is merged **and** its apply is approved.

To refuse this version, close the pull request without a merge, or the issue as not planned: the
pipeline then waits for another one.
"""


class Mistake(Exception):
    """The roles are not written as this script expects: somebody must correct them."""


class Doubt(Exception):
    """The program of a release is not what its publisher says, or nothing proves it."""


def order(version):
    """What sorts the versions, v1.37.4+k3s2 after v1.37.4+k3s1. None for a pre-release."""
    found = VERSION.fullmatch(version)
    return tuple(int(part or 0) for part in found.groups()) if found else None


@dataclass(frozen=True)
class Pin:
    role: str
    name: str  # k3s, cilium_helm: how the variables start
    path: str
    value: str  # the variable that holds the version: the version, or an address
    version: str
    url: str
    checksum: str
    source: dict  # the comment, with the list of the signers

    @property
    def program(self):
        return self.source["releases"].split("/")[1]

    def url_of(self, version):
        return self.url.replace(self.version.replace("+", "%2B"), version.replace("+", "%2B"))

    def fill(self, text, version):
        file = self.url_of(version).rsplit("/", 1)[1]
        return text.replace("{file}", file).replace("{version}", version.replace("+", "%2B"))

    def rewrite(self, root, version, checksum):
        """The new content of the files that hold the pin: the role, its page, and the release
        that the test of the upgrade starts from, when it has one. The rest is left as it is."""
        value = self.value.replace(self.version, version)
        new = {}
        for path in (*sorted((root / "roles" / self.role).rglob("*")), root / f"docs/reference/roles/{self.role}.md"):
            if path.is_file():
                old = path.read_text()
                text = re.sub(rf"(?<![\w.]){re.escape(self.value)}(?![\w.])", lambda _: value, old)
                text = text.replace(self.checksum, checksum)
                if text != old:
                    new[str(path.relative_to(root))] = text
        start = root / "tests" / self.role / "upgrade.yml"
        if start.exists():
            old = text = start.read_text()
            for variable, value in (("version", self.version), ("checksum", self.checksum)):
                text = re.sub(rf"^({self.name}_{variable}: ).*$", rf"\g<1>{value}", text, flags=re.MULTILINE)
            if text != old:
                new[str(start.relative_to(root))] = text
        return new


# --- What the roles pin -----------------------------------------------------


def read_source(path, text):
    source = {"signer": []}
    for line in text.splitlines():
        key, _, value = line.removeprefix("#").strip().partition(": ")
        if key == "signer":
            source["signer"].append(value)
        elif key in source:
            raise Mistake(f"{path}: {key} is there twice")
        else:
            source[key] = value
    needed = {"releases", "series", "checksums", "signature", "signer"}
    signed = source.get("signature") != "none"
    if signed:
        needed.add("keys")
    if not needed <= source.keys() <= needed | {"channel"} or source["series"] not in SERIES:
        raise Mistake(f"{path}: the comment of the updates is not as scripts/role-updates.py describes it")
    if signed and not (source["signer"] and all(re.fullmatch("[0-9A-F]{40}", one) for one in source["signer"])):
        raise Mistake(f"{path}: a signer is the fingerprint of a key, 40 hexadecimal digits")
    if not re.fullmatch(r"[\w.-]+/[a-z0-9-]+", source["releases"], re.ASCII):
        raise Mistake(f"{path}: releases is not a project of GitHub")
    return source


def read_pin(root, role, path, found):
    name, value = found["name"], found["value"]
    if found["what"] == "version":
        version = value
        texts = [one.read_text() for one in (root / "roles" / role).glob("*/main.yml")]
        urls = {url for text in texts for url in re.findall(rf"^{name}_url: (.+)$", text, re.MULTILINE)}
        if len(urls) != 1:
            raise Mistake(f"{path}: {name}_url must give the address of {name}_version")
        url = re.sub(rf"\{{\{{ *{name}_version *(\| *urlencode *)?\}}\}}", version.replace("+", "%2B"), urls.pop())
    else:
        url = value
        inside = set(re.findall(r"v?\d+\.\d+\.\d+", url))
        if len(inside) != 1:
            raise Mistake(f"{path}: {name}_url must hold one version")
        version = inside.pop()
    if order(version) is None or "{" in url or not url.startswith("https://"):
        raise Mistake(f"{path}: cannot read the version and the address of {name}")
    return Pin(role, name, path, value, version, url, found["checksum"], read_source(path, found["source"]))


def discover(root):
    """The pins of the roles. A Mistake names every download that no pin explains."""
    pins, wrong = [], []
    for path in sorted((root / "roles").rglob("*.yml")):
        name = str(path.relative_to(root))
        text = path.read_text()
        found = [read_pin(root, name.split("/")[1], name, one) for one in PIN.finditer(text)]
        if len(found) != len(re.findall(r"^# Updates:", text, re.MULTILINE)):
            wrong.append(f"{name}: a comment of the updates is not right before a version, or an address, and a checksum")
        pins += found
    for path in sorted((root / "roles").rglob("*")):
        if not path.is_file() or path.suffix == ".md":
            continue
        name = str(path.relative_to(root))
        mine = [pin for pin in pins if pin.role == name.split("/")[1]]
        known = {text for pin in mine for text in (pin.checksum, pin.url, f"{pin.name}_version: {pin.value}")}
        # The comments of the pins hold addresses too.
        text = PIN.sub(lambda one: one[0].replace(one["source"], ""), path.read_text(errors="replace"))
        for one in PINNED.findall(text):
            if one not in known:
                wrong.append(f"{name}: {one} is pinned without a comment that says where its updates are")
    for directory in ("inventories", "playbooks"):
        for path in sorted((root / directory).rglob("*.yml")):
            for pin in pins:
                if re.search(rf"^\s*{pin.name}_(version|url|checksum):", path.read_text(), re.MULTILINE):
                    wrong.append(f"{path.relative_to(root)}: replaces {pin.name} of {pin.path}: an update would not reach it")
    names = [pin.program for pin in pins]
    if len(names) != len(set(names)):
        wrong.append("two roles download the same program: their updates would have the same name")
    if wrong:
        raise Mistake("\n".join(wrong))
    return pins


# --- What is published ------------------------------------------------------


def api(path):
    token = os.environ.get("GH_TOKEN")
    return updates.fetch(f"https://api.github.com/{path}", {"Authorization": f"Bearer {token}"} if token else {})


def releases(project):
    """The tags of the last 100 releases, without the drafts and the pre-releases."""
    found = api(f"repos/{project}/releases?per_page=100")
    return [one["tag_name"] for one in found if not one["draft"] and not one["prerelease"]]


def channel(address):
    """The version that a channel gives: <address of the channels of k3s>#<name of the channel>."""
    address, _, name = address.partition("#")
    found = [one.get("latest") for one in updates.fetch(address)["data"] if one["id"] == name]
    if len(found) != 1 or order(found[0] or "") is None:
        raise Doubt(f"no version in the channel {name} of {address}")
    return found[0]


def choose(pin, tags, limit, published, now, days):
    """What to propose: the newest version of the current series, and the newest one of the next
    series, that is {False: version, True: version}. Neither an older one, nor a series further."""
    size = SERIES[pin.source["series"]]
    current = order(pin.version)
    newer = {tag for tag in tags if order(tag) and order(tag) > current and (not limit or order(tag) <= order(limit))}
    following = (*current[: size - 1], current[size - 1] + 1)
    others = {order(tag)[:size] for tag in newer} - {current[:size]}
    if others and following not in others:
        raise Doubt(f"{pin.program}: no release between {pin.version} and {'.'.join(map(str, min(others)))}")
    found = {}
    for step, series in ((False, current[:size]), (True, following)):
        candidates = sorted((tag for tag in newer if order(tag)[:size] == series), key=order, reverse=True)
        chosen, waiting = updates.matured(candidates, published, days, now)
        for tag in waiting:
            print(f"{pin.program} {tag} waits: it is less than {days} days old", file=sys.stderr)
        if chosen:
            found[step] = chosen
    return found


def download(url, limit=1_000_000, keep=True):
    """The SHA-256 of what an address holds, and its content when it is kept."""
    if not url.startswith("https://"):
        raise Doubt(f"not an https address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "update-check"})  # noqa: S310
    digest, content, size = hashlib.sha256(), [], 0
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
            while part := answer.read(1 << 20):
                size += len(part)
                if size > limit:
                    raise Doubt(f"{url} holds more than {limit} bytes")
                digest.update(part)
                if keep:
                    content.append(part)
    except urllib.error.HTTPError as error:
        raise Doubt(f"{url} answers {error.code}") from error
    return digest.hexdigest(), b"".join(content)


def signer(content, signature, keys):
    """The fingerprint of the key that signed a content, or None."""
    with tempfile.TemporaryDirectory() as directory:
        home = Path(directory)
        for name, data in (("content", content), ("signature", signature), ("keys", keys)):
            (home / name).write_bytes(data)

        def gpg(*arguments):
            command = ["gpg", "--batch", "--no-autostart", f"--homedir={home}", "--status-fd=1", *arguments]
            return subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)

        gpg("--import", str(home / "keys"))
        done = gpg("--verify", str(home / "signature"), str(home / "content"))
    good = re.search(r"^\[GNUPG:\] GOODSIG ", done.stdout, re.MULTILINE)
    valid = re.findall(r"^\[GNUPG:\] VALIDSIG .* ([0-9A-F]{40})$", done.stdout, re.MULTILINE)
    return valid[0] if done.returncode == 0 and good and len(valid) == 1 else None


def verify(pin, version):
    """The SHA-256 of the program of a release, and the sentences that say what was compared."""
    url = pin.url_of(version)
    directory, file = url.rsplit("/", 1)
    where = pin.fill(pin.source["checksums"], version)
    where = where if "://" in where else f"{directory}/{where}"
    _, listed = download(where)
    said = re.findall(rf"^([0-9a-f]{{64}}) [ *]?{re.escape(file)}\r?$", listed.decode("utf-8", "replace"), re.MULTILINE)
    if len(said) != 1:
        raise Doubt(f"{where} does not hold one SHA-256 of {file}")
    actual, _ = download(url, LARGEST, keep=False)
    if actual != said[0]:
        raise Doubt(f"{url} has the SHA-256 {actual}, and its publisher says {said[0]}")
    proofs = [f"The program was downloaded: its SHA-256 is the one of [the file of the publisher]({where})."]

    if url.startswith(f"https://github.com/{pin.source['releases']}/releases/download/"):
        assets = api(f"repos/{pin.source['releases']}/releases/tags/{version}")["assets"]
        kept = next((one.get("digest") for one in assets if one["name"] == file), None)
        if kept and kept != f"sha256:{actual}":
            raise Doubt(f"{url} has the SHA-256 {actual}, and GitHub computed another one when it was published")
        if kept:
            proofs.append("It is also the one that GitHub computed when the file was published.")

    if pin.source["signature"] == "none":
        proofs.append("**The publisher does not sign it**: the proof is only as good as its account on GitHub.")
    else:
        address = pin.fill(pin.source["signature"], version)
        key = signer(listed, download(address)[1], download(pin.source["keys"])[1])
        if key not in pin.source["signer"]:
            raise Doubt(f"{address} is not a signature by a key that {pin.path} names: {key or 'not valid'}")
        proofs.append(f"The file of the publisher is [signed]({address}) by the key `{key}`, which the role names.")
    return actual, proofs


# --- The commands -----------------------------------------------------------


def suites(files):
    """The tests of the roles that these files need, as the ci chooses them."""
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / "scripts" / "changed-tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [name for name in module.sort(ROOT, module.select(ROOT, files))["roles"] if (ROOT / "roles" / name).is_dir()]


def find(days, owner=None):
    """The updates to propose. With a Doubt, an update only has its problem, for its issue."""
    now, found = datetime.now(UTC), []
    publisher = updates.Publisher(ROOT, author=owner) if owner else None
    for pin in discover(ROOT):
        known = {}

        def published(tag, pin=pin, known=known):
            known[tag] = updates.github_release(pin.source["releases"], tag)
            return known[tag]["published"]

        limit = channel(pin.source["channel"]) if "channel" in pin.source else None
        if limit and order(limit) < order(pin.version):
            print(f"::warning::{pin.program} {pin.version} is newer than its channel, {limit}", file=sys.stderr)
        for step, version in choose(pin, releases(pin.source["releases"]), limit, published, now, days).items():
            id = f"{KIND}/{pin.program}{'-next' if step else ''}"
            if publisher and publisher.refused(id, version):
                print(f"{pin.program} {version} was refused", file=sys.stderr)
                continue
            update = {"id": id, "from": pin.version, "to": version, **known[version], "tests": []}
            update["notes"] = updates.quote(update["notes"])
            try:
                update["checksum"], update["proofs"] = verify(pin, version)
                update["tests"] = ["checks", *suites(list(pin.rewrite(ROOT, version, update["checksum"])))]
            except Doubt as doubt:
                update["problem"] = str(doubt)
            found.append(update)
    return found


def pin_of(id):
    return next((pin for pin in discover(ROOT) if id in (f"{KIND}/{pin.program}", f"{KIND}/{pin.program}-next")), None)


def files_of(update):
    """The pin that an update is about, and the new files, made again from its version and its
    checksum only. It must be a possible step from what the roles pin now."""
    pin = pin_of(update["id"])
    if pin is None or update["from"] != pin.version:
        raise updates.Refused(f"not an update of what the roles pin: {update['id']} from {update['from']}")
    old, new, size = order(pin.version), order(update["to"]), SERIES[pin.source["series"]]
    if not new or new <= old or (new[:size] != old[:size]) != update["id"].endswith("-next"):
        raise updates.Refused(f"not a step from {pin.version}: {update['to']}")
    if "problem" in update:
        return pin, {}
    if not re.fullmatch("[0-9a-f]{64}", update["checksum"]):
        raise updates.Refused(f"not a SHA-256: {update['checksum']}")
    return pin, pin.rewrite(ROOT, update["to"], update["checksum"])


def components():
    """The programs of others that kubernetes/ installs, for a person to check."""
    found = []
    for path in sorted((ROOT / "kubernetes" / "components").glob("*/source.yaml")):
        for url, tag in re.findall(r"^  url: (\S+)\n  ref:\n(?:    #.*\n)*    tag: (\S+)", path.read_text(), re.MULTILINE):
            if "/goabonga/" not in url:
                found.append(f"- [ ] `{url.rsplit('/', 1)[1]}` {tag}")
    return "\n".join(dict.fromkeys(found))


def describe(update, pin, results, silence, run):
    """The summary and the details of an update."""
    step = update["id"].endswith("-next")
    lines = [
        f"`{pin.path}` pins {pin.program} `{pin.version}`. The release `{update['to']}` was published on "
        f"{update['published'][:10]}: [its page]({update['url']}).\n"
    ]
    if step:
        lines.append(f"**This is a new {pin.source['series']} version**, proposed apart from the updates of the current one.\n")
    if "problem" in update:
        lines.append(f"> [!CAUTION]\n> Nothing is proposed: {update['problem']}\n")
    else:
        lines += [f"SHA-256: `{update['checksum']}`\n", *(f"- {proof}" for proof in update["proofs"]), ""]
        lines += ["## Tests\n", f"In [this run]({run}):\n", "| Tests | Result |", "| --- | --- |"]
        lines += [f"| `{name}` | {results.get(name, 'did not run')} |" for name in update["tests"]]
        lines.append("")
    took = f"In the tests, the API did not answer for {silence} seconds." if silence is not None else "It was not measured."
    lines.append(WARNINGS.get(pin.role, "").replace("{silence}", took))
    if step and pin.role == "k3s":
        minor = ".".join(map(str, order(update["to"])[:2]))
        lines += [
            f"## To check by hand: what supports Kubernetes {minor}\n",
            "No component says it in a way that a program can trust. Read the page of each one that lists the",
            "versions of Kubernetes it supports, and upgrade it first when it needs it:\n",
            components() + "\n",
        ]
    lines.append(DEPLOYMENT)
    return "\n".join(lines), f"\n## Release notes\n\n{update['notes']}\n"


def results_of(repository, run):
    """What GitHub says of the jobs of a run: {id: {tests: conclusion}}."""
    command = ["gh", "run", "view", run, f"--repo={repository}", "--json=jobs"]
    jobs = json.loads(subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True).stdout)["jobs"]
    found = {}
    for job in jobs:
        if name := re.fullmatch(r"test \((\S+), (\S+)\)", job["name"]):
            found.setdefault(name[1], {})[name[2]] = job["conclusion"] or "did not end"
    return found


def silence_of(directory, id):
    """The seconds that a test measured. That job ran the new program: only a number is read."""
    path = Path(directory) / id.split("/")[1]
    text = path.read_bytes()[:5] if path.is_file() and not path.is_symlink() else b""
    return int(text) if re.fullmatch(rb"\d{1,4}", text) else None


def publish(found, results, reports, run, dry_run=False, owner="@me"):
    """Writes the updates, and gives what could not be written."""
    publisher = updates.Publisher(ROOT, os.environ.get("ASSIGNEE", ""), dry_run, owner)
    wrong = []
    for update in found:
        try:
            pin, files = files_of(update)
            done = results.get(update["id"], {})
            passed = bool(update["tests"]) and all(done.get(name) == "success" for name in update["tests"])
            summary, details = describe(update, pin, done, silence_of(reports, update["id"]), run)
            kind = "feat" if update["id"].endswith("-next") else "fix"
            title = f"{kind}({pin.role}): upgrade {pin.program} to {update['to']}"
            proposed = updates.Update(
                id=update["id"],
                to=update["to"],
                title=title,
                summary=summary,
                details=details,
                commits=[updates.Commit(title, files)] if files else [],
                passed=passed,
                problem=update.get("problem", ""),
            )
            state = publisher.publish(
                proposed, lambda path, old, new, files=files: "" if files.get(path) == new else "not the expected content"
            )
            print(f"{update['id']} {update['to']}: {state}")
        except updates.Refused as error:
            wrong.append(f"{update['id']}: {error}")
    keep = {update["id"] for update in found}
    for issue in publisher.issues:
        id, to = str(issue["marker"].get("id")), str(issue["marker"].get("to"))
        pin = pin_of(id)
        # One that is still newer than the role, but that this run did not find, stays open.
        if pin and (order(to) or (0,)) > order(pin.version):
            keep.add(id)
    for id in publisher.close(KIND, keep, "The role has this version, or a newer one.\n"):
        print(f"{id}: closed")
    return wrong


def main():
    parser = argparse.ArgumentParser(description="Proposes the new releases of the programs that the roles download.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    finding = commands.add_parser("find")
    finding.add_argument("--days", type=int, default=7)
    finding.add_argument("--owner")
    commands.add_parser("apply")
    publishing = commands.add_parser("publish")
    publishing.add_argument("--dry-run", action="store_true")
    publishing.add_argument("--owner", default="@me")
    options = parser.parse_args()
    try:
        if options.command == "check":
            for pin in discover(ROOT):
                print(f"{pin.path}: {pin.program} {pin.version}")
        elif options.command == "find":
            print(json.dumps(find(options.days, options.owner)))
        elif options.command == "apply":
            for path, text in files_of(json.loads(os.environ["UPDATE"]))[1].items():
                (ROOT / path).write_text(text)
                print(path)
        else:
            repository, run = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
            address = f"https://github.com/{repository}/actions/runs/{run}"
            reports = os.environ.get("REPORTS", "reports")
            wrong = publish(
                json.loads(os.environ["UPDATES"]),
                results_of(repository, run),
                reports,
                address,
                options.dry_run,
                options.owner,
            )
            if wrong:
                sys.exit("\n".join(wrong))
    except (Mistake, Doubt, updates.Refused) as error:
        sys.exit(f"{type(error).__name__}: {error}")


if __name__ == "__main__":
    main()

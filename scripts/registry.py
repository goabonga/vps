#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Reads what the registries of images and GitHub publish, for the pipelines of the updates.

It only reads, and nothing that it downloads is run. The content of an image or of a chart is
checked against its digest. An account is never needed: a registry gives a token to anyone.

  Registry    the tags, the digests and the files of an image or of a chart
  GitHub      the releases of a project, and the commit of a tag
  Tag         a tag cut in a version and what surrounds it
  newer       the tags that follow another one
  compare     what two reports of Trivy do not share

Usage: scripts/registry.py <repository> <tag>
  Prints the digest of a tag, such as docker.io/library/redis 8.12.2-alpine, and the newer tags.
"""

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

INDEXES = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
MANIFESTS = (
    *INDEXES,
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# The name of a registry in an image is not always its address.
ADDRESSES = {"docker.io": "registry-1.docker.io"}
TRIES = 5
PAGES = 200
LARGEST = 64 * 1024 * 1024


class Unreachable(Exception):
    """A server does not answer, or refuses: nothing can be said of what it holds."""


class Tag(NamedTuple):
    """v1.12.0-distroless is the prefix v, the numbers 1.12.0 and the suffix -distroless."""

    prefix: str
    numbers: tuple
    # Grafana corrects a release that exists: 13.4.1-security-01 follows 13.4.1.
    security: int
    suffix: str
    text: str

    @classmethod
    def parse(cls, text):
        """None when the tag does not start with a version, such as latest."""
        found = re.fullmatch(r"(v?)(\d+(?:\.\d+)*)(?:-security-(\d+))?((?:[-+_].*)?)", text)
        if not found:
            return None
        return cls(found[1], tuple(map(int, found[2].split("."))), int(found[3] or 0), found[4], text)

    @property
    def order(self):
        return self.numbers, self.security

    @property
    def version(self):
        """The version alone: 1.12.0."""
        return ".".join(map(str, self.numbers)) + (f"-security-{self.security:02}" if self.security else "")


def newer(current, tags):
    """The tags that follow the current one, the oldest first.

    They have the same prefix, the same suffix and as many numbers. A pre-release has another
    suffix, and so has the image made for another system.
    """
    current = Tag.parse(current)
    if current is None:
        return []
    found = {
        tag
        for tag in map(Tag.parse, tags)
        if tag
        and (tag.prefix, tag.suffix, len(tag.numbers)) == (current.prefix, current.suffix, len(current.numbers))
        and tag.order > current.order
    }
    return sorted(found, key=lambda tag: tag.order)


class Client:
    """Asks a server over HTTPS, again when it is busy."""

    def __init__(self, open=urllib.request.urlopen, wait=time.sleep):
        self.open = open
        self.wait = wait

    def request(self, address, headers, authorization=None):
        """The headers and the content of an answer. An error 401 goes through."""
        if not address.startswith("https://"):
            raise Unreachable(f"{address} is not an HTTPS address")
        for left in reversed(range(TRIES)):
            request = urllib.request.Request(address, headers=headers)  # noqa: S310 - only HTTPS, see above
            if authorization:
                # Not for the server that a registry sends to for the files.
                request.add_unredirected_header("Authorization", authorization)
            try:
                with self.open(request, timeout=60) as answer:
                    content = answer.read(LARGEST + 1)
                    if len(content) > LARGEST:
                        raise Unreachable(f"{address} answers with too much")
                    return answer.headers, content
            except urllib.error.HTTPError as error:
                if error.code == 401:
                    raise
                if not left or (error.code != 429 and error.code < 500):
                    raise Unreachable(f"{address} answers {error.code}") from error
                asked = error.headers.get("Retry-After") or ""
                delay = min(int(asked), 120) if asked.isdigit() else 2 ** (TRIES - left)
            except (OSError, urllib.error.URLError) as error:
                if not left:
                    raise Unreachable(f"{address} does not answer: {error}") from error
                delay = 2 ** (TRIES - left)
            self.wait(delay)


class Registry(Client):
    """Repositories are named as in an image: docker.io/library/redis, ghcr.io/openbao/openbao."""

    def __init__(self, open=urllib.request.urlopen, wait=time.sleep):
        super().__init__(open, wait)
        self.tokens = {}

    def get(self, repository, path, accept):
        name, _, project = repository.partition("/")
        address = f"https://{ADDRESSES.get(name, name)}/v2/{project}/{path}"
        headers = {"Accept": accept}
        try:
            return address, *self.request(address, headers, self.tokens.get(repository))
        except urllib.error.HTTPError as error:
            self.tokens[repository] = self.token(project, error.headers.get("WWW-Authenticate") or "", address)
        try:
            return address, *self.request(address, headers, self.tokens[repository])
        except urllib.error.HTTPError as error:
            raise Unreachable(f"{address} answers {error.code}") from error

    def token(self, project, challenge, address):
        """The token that a registry gives to anyone who asks to read."""
        asked = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        if "realm" not in asked:
            raise Unreachable(f"{address} wants an account")
        query = urllib.parse.urlencode({"service": asked.get("service", ""), "scope": f"repository:{project}:pull"})
        try:
            answer = json.loads(self.request(f"{asked['realm']}?{query}", {})[1])
        except urllib.error.HTTPError as error:
            raise Unreachable(f"{address} wants an account") from error
        return f"Bearer {answer.get('token') or answer.get('access_token')}"

    def tags(self, repository):
        """Every tag of a repository."""
        found = []
        path = "tags/list?n=1000"
        for _ in range(PAGES):
            address, headers, content = self.get(repository, path, "application/json")
            found += json.loads(content).get("tags") or []
            following = re.search(r'<([^>]+)>;\s*rel="?next', headers.get("Link") or "")
            if not following:
                return found
            path = "tags/list?" + urllib.parse.urlsplit(urllib.parse.urljoin(address, following[1])).query
        raise Unreachable(f"{repository} has too many tags")

    def read(self, repository, reference):
        """The digest and the content of a manifest: the index of the platforms when there is one."""
        _, headers, content = self.get(repository, f"manifests/{reference}", ", ".join(MANIFESTS))
        digest = f"sha256:{hashlib.sha256(content).hexdigest()}"
        said = reference if DIGEST.fullmatch(reference) else headers.get("Docker-Content-Digest")
        if said and said != digest:
            raise Unreachable(f"{repository} gives for {reference} a content that is not the one of {said}")
        return digest, json.loads(content)

    def digest(self, repository, reference):
        return self.read(repository, reference)[0]

    def manifest(self, repository, reference):
        return self.read(repository, reference)[1]

    def platform(self, repository, reference, platform="linux/amd64"):
        """The digest of what a platform runs: an index also changes for the other ones."""
        digest, manifest = self.read(repository, reference)
        if "manifests" not in manifest:
            return digest
        for item in manifest["manifests"]:
            made = item.get("platform", {})
            if f"{made.get('os')}/{made.get('architecture')}" == platform:
                return item["digest"]
        raise Unreachable(f"{repository} has nothing for {platform} at {reference}")

    def blob(self, repository, digest):
        """A file of an image or of a chart."""
        content = self.get(repository, f"blobs/{digest}", "*/*")[2]
        if f"sha256:{hashlib.sha256(content).hexdigest()}" != digest:
            raise Unreachable(f"{repository} gives another content for {digest}")
        return content

    def image(self, repository, reference, platform="linux/amd64"):
        """How an image is made: its labels, its user, its variables, its date."""
        manifest = self.manifest(repository, self.platform(repository, reference, platform))
        return json.loads(self.blob(repository, manifest["config"]["digest"]))

    def moved(self, repository, tag, digest):
        """The digest that a tag has now, when it is not the given one anymore."""
        now = self.digest(repository, tag)
        return None if now == digest else now


class GitHub(Client):
    """Projects are named <owner>/<name>. A token, which needs no right, allows more requests."""

    def __init__(self, token="", open=urllib.request.urlopen, wait=time.sleep):
        super().__init__(open, wait)
        self.authorization = f"Bearer {token}" if token else None

    def get(self, path):
        address = f"https://api.github.com/{path}"
        try:
            return json.loads(self.request(address, {"Accept": "application/vnd.github+json"}, self.authorization)[1])
        except urllib.error.HTTPError as error:
            raise Unreachable(f"{address} answers {error.code}") from error

    def releases(self, project):
        """The last 100 releases, the newest first."""
        return [
            {
                "tag": item["tag_name"],
                "published": item["published_at"],
                "prerelease": item["prerelease"],
                "draft": item["draft"],
                "notes": item["body"] or "",
                "url": item["html_url"],
            }
            for item in self.get(f"repos/{project}/releases?per_page=100")
        ]

    def commit(self, project, tag):
        """The commit of a tag, also when the tag is an object of its own."""
        return self.get(f"repos/{project}/commits/{urllib.parse.quote(f'refs/tags/{tag}', safe='')}")["sha"]


def compare(old, new):
    """The known vulnerabilities that a new image corrects, adds and still has.

    They come from the JSON reports of Trivy. The same one in two packages counts twice.
    """

    def read(report):
        return {
            (item["VulnerabilityID"], item["PkgName"]): {
                "id": item["VulnerabilityID"],
                "package": item["PkgName"],
                "severity": item.get("Severity", "UNKNOWN"),
                "version": item.get("InstalledVersion", ""),
                "fixed": item.get("FixedVersion", ""),
            }
            for result in report.get("Results") or []
            for item in result.get("Vulnerabilities") or []
        }

    old, new = read(old), read(new)
    order = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")

    def pick(found, wanted):
        items = [found[key] for key in found if wanted(key)]
        return sorted(items, key=lambda item: (order.index(item["severity"]), item["id"], item["package"]))

    return {
        "corrected": pick(old, lambda key: key not in new),
        "added": pick(new, lambda key: key not in old),
        "left": pick(new, lambda key: key in old),
    }


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    repository, tag = sys.argv[1:]
    registry = Registry()
    print(registry.digest(repository, tag))
    for found in newer(tag, registry.tags(repository)):
        print(found.text)


if __name__ == "__main__":
    main()

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Registries that only exist in memory, for the tests of what reads them."""

import hashlib
import io
import json
import urllib.error
import urllib.parse
from email.message import Message

INDEX = "application/vnd.oci.image.index.v1+json"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"


def digest(content):
    return f"sha256:{hashlib.sha256(content).hexdigest()}"


class Answer(io.BytesIO):
    def __init__(self, content, **headers):
        super().__init__(content)
        self.headers = Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


class Registries:
    """Its method open() takes the place of urlopen(). A token is asked for, as the real ones do."""

    page = 2

    def __init__(self):
        self.repositories = {}
        self.pages = {}
        self.asked = []
        # What the next requests get instead of an answer: an HTTP code, or an exception.
        self.failures = []

    def push(self, repository, tag, config=None, platforms=("linux/amd64", "linux/arm64"), annotations=None, layers=()):
        """An image, or a chart when it has no platform. Gives the digest of its tag."""
        files = self.repositories.setdefault(repository, {"tags": {}, "content": {}})

        def store(content):
            files["content"][digest(content)] = content
            return digest(content)

        def manifest(platform):
            made = store(json.dumps({**(config or {}), "platform": platform}).encode())
            kept = [{"digest": store(content)} for content in layers]
            wanted = {"mediaType": MANIFEST, "config": {"digest": made}, "layers": kept, "annotations": annotations}
            return store(json.dumps(wanted).encode())

        if platforms:
            items = []
            for platform in platforms:
                system, architecture = platform.split("/")
                names = {"os": system, "architecture": architecture}
                items.append({"digest": manifest(platform), "platform": names})
            made = store(json.dumps({"mediaType": INDEX, "manifests": items, "annotations": annotations}).encode())
        else:
            made = manifest(None)
        files["tags"][tag] = made
        return made

    def fail(self, address, code, **headers):
        fields = Message()
        for name, value in headers.items():
            fields[name.replace("_", "-")] = value
        raise urllib.error.HTTPError(address, code, "refused", fields, io.BytesIO(b""))

    def open(self, request, timeout):
        address = urllib.parse.urlsplit(request.full_url)
        self.asked.append(request)
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            self.fail(request.full_url, failure)
        if request.full_url in self.pages:
            return Answer(json.dumps(self.pages[request.full_url]).encode())
        if address.netloc == "auth.test":
            return Answer(json.dumps({"token": "for anyone"}).encode())
        host = {"registry-1.docker.io": "docker.io"}.get(address.netloc, address.netloc)
        for repository, files in self.repositories.items():
            start = f"/v2/{repository.removeprefix(f'{host}/')}/"
            if not repository.startswith(f"{host}/") or not address.path.startswith(start):
                continue
            if request.get_header("Authorization") is None and "Authorization" not in request.unredirected_hdrs:
                challenge = f'Bearer realm="https://auth.test/token",service="{host}"'
                self.fail(request.full_url, 401, WWW_Authenticate=challenge)
            return self.answer(files, address, address.path.removeprefix(start), request.full_url)
        self.fail(request.full_url, 404)

    def answer(self, files, address, path, asked):
        if path == "tags/list":
            query = dict(urllib.parse.parse_qsl(address.query))
            names = sorted(files["tags"])
            start = names.index(query["last"]) + 1 if "last" in query else 0
            shown = names[start : start + self.page]
            more = {}
            if start + self.page < len(names):
                more["Link"] = f'<{address.path}?last={shown[-1]}&n=1000>; rel="next"'
            return Answer(json.dumps({"tags": shown}).encode(), **more)
        _, _, reference = path.partition("/")
        found = files["tags"].get(reference, reference)
        if found not in files["content"]:
            self.fail(asked, 404)
        return Answer(files["content"][found], Docker_Content_Digest=found)

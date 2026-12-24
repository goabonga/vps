# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Lets ZAP in: without a secret, it only sees that the routes of sillage refuse it.

Opens a space in the running stack, fills it, and writes in the directory given the OpenAPI
schema of the api with the addresses and the bodies that really exist there. Prints the value of
the Authorization header. The space lives as long as the stack.
"""

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

# From this machine, and from the network of ZAP.
API, SCANNED = "http://127.0.0.1:8002", "http://api-unlimited:8000"

SBOM = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.6",
    "components": [
        {"type": "library", "name": "lodash", "purl": "pkg:npm/lodash@4.17.15"}
    ],
}

# They would lock ZAP out: the space, or its secret, would be gone.
LEFT_OUT = [("/space", "delete"), ("/space/key", "post")]


class Space:
    def __init__(self) -> None:
        self.http = httpx.Client(base_url=f"{API}/api/sillage", timeout=20)
        key = self.call("POST", "/spaces", json={"name": "ZAP"})["key"]
        self.authorization = f"Bearer {key}"
        self.http.headers["Authorization"] = self.authorization

    def call(self, method: str, path: str, **options: Any) -> Any:
        return self.http.request(method, path, **options).raise_for_status().json()

    def product(self, name: str) -> dict[str, str]:
        """A product, with a version and a token."""
        body = {"name": name, "private_prefixes": []}
        product = self.call("POST", "/products", json=body)["id"]
        sent = self.call("PUT", f"/products/{product}/versions/1.0", json=SBOM)
        self.call("POST", f"/products/{product}/tokens", json={"name": "ZAP"})
        (token,) = self.call("GET", f"/products/{product}/tokens")
        return {
            "product_id": product,
            "version_id": sent["id"],
            "token_id": token["id"],
            "name": "1.0",
        }


def described(space: Space) -> dict[str, Any]:
    """The schema of the api, whose examples ZAP starts from."""
    kept, lost = space.product("kept"), space.product("deleted")
    day = "2026-01-31"
    queries = {"shipped_on": day, "supported_until": day, "customers": 1, "days": 7}
    bodies: dict[str, Any] = {
        # A file, which has no model.
        "": SBOM,
        "NewSpace": {"name": "ZAP"},
        "ProductBody": {"name": "ZAP", "private_prefixes": ["@zap/"]},
        "TokenBody": {"name": "ZAP"},
        "VersionBody": {
            "shipped_on": day,
            "supported_until": None,
            "customers": 1,
        },
        "DecisionBody": {
            "versions": [kept["version_id"]],
            "vulnerabilities": ["CVE-2020-8203"],
            "status": "fixed",
            "justification": "",
            "detail": "ZAP",
            "fixed_in": "2.0",
            "author": "ZAP",
        },
    }
    schema: dict[str, Any] = httpx.get(f"{API}/api/openapi.json").json()
    schema["servers"] = [{"url": SCANNED}]
    for path, method in LEFT_OUT:
        del schema["paths"][f"/api/sillage{path}"][method]
    for operations in schema["paths"].values():
        for method, operation in operations.items():
            values = {**(lost if method == "delete" else kept), **queries}
            for parameter in operation.get("parameters", []):
                if parameter["name"] in values:
                    parameter["example"] = values[parameter["name"]]
            for content in operation.get("requestBody", {}).get("content", {}).values():
                name = content["schema"].get("$ref", "").rpartition("/")[2]
                if name in bodies:
                    content["example"] = bodies[name]
    return schema


def wait() -> None:
    """The container of the api was only just started."""
    deadline = time.monotonic() + 60
    while True:
        try:
            httpx.get(f"{API}/api/ready").raise_for_status()
            return
        except httpx.HTTPError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


if __name__ == "__main__":
    wait()
    space = Space()
    Path(sys.argv[1], "openapi.json").write_text(json.dumps(described(space)))
    print(space.authorization)

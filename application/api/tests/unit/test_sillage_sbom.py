# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reader of SBOM files, with files that are right, wrong and hostile."""

import json
from typing import Any

import pytest

from vps_api.sillage.purl import Purl
from vps_api.sillage.sbom import (
    MAX_BYTES,
    MAX_COMPONENTS,
    Reason,
    SbomError,
    Skipped,
    read_sbom,
)


def cyclonedx(*components: Any, **more: Any) -> bytes:
    document = {"bomFormat": "CycloneDX", "specVersion": "1.6", **more}
    return json.dumps({**document, "components": components}).encode()


def library(purl: str, **more: Any) -> dict[str, Any]:
    return {"type": "library", "name": "ignored", "purl": purl, **more}


@pytest.mark.parametrize(
    ("text", "package", "canonical"),
    [
        ("pkg:npm/lodash@4.17.21", "lodash", "pkg:npm/lodash@4.17.21"),
        ("pkg:npm/%40a/b@1.0.0", "@a/b", "pkg:npm/%40a/b@1.0.0"),
        ("pkg:npm/@a/b@1.0.0", "@a/b", "pkg:npm/%40a/b@1.0.0"),
        ("pkg:pypi/Flask_Login@1", "flask-login", "pkg:pypi/flask-login@1"),
        ("pkg:maven/g.a/b@1?type=jar#x", "g.a:b", "pkg:maven/g.a/b@1"),
        ("pkg:golang/a.b/c/d@v1#sub", "a.b/c/d", "pkg:golang/a.b/c/d@v1"),
        ("pkg:cargo/time@1.0%2B2", "time", "pkg:cargo/time@1.0%2B2"),
        ("PKG:NuGet/Some.Name@1", "Some.Name", "pkg:nuget/Some.Name@1"),
    ],
)
def test_a_package_url_has_one_form(text: str, package: str, canonical: str) -> None:
    purl = Purl.parse(text)

    assert purl
    assert purl.package == package
    assert str(purl) == canonical
    assert Purl.parse(canonical) == purl


@pytest.mark.parametrize(
    "text",
    [
        "",
        "lodash@1",
        "pkg:",
        "pkg:npm",
        "pkg:npm/",
        "pkg:npm/@1",
        "pkg:n pm/a@1",
        "pkg:npm/a%00b@1",
        "pkg:npm/a@1%0a2",
        "pkg:npm/a@garbage version",
        "pkg:npm/" + "a" * 600,
    ],
)
def test_a_bad_package_url_is_not_a_package(text: str) -> None:
    assert Purl.parse(text) is None


def test_cyclonedx_components_are_read_once_and_sorted() -> None:
    nested = library("pkg:npm/b@2", components=[library("pkg:npm/a@1")])

    sbom = read_sbom(cyclonedx(nested, library("pkg:npm/a@1?x=y")))

    assert sbom.format == "CycloneDX 1.6"
    assert [item.purl for item in sbom.components] == ["pkg:npm/a@1", "pkg:npm/b@2"]
    assert sbom.components[0].package == "a"
    assert sbom.components[0].ecosystem == "npm"
    assert sbom.skipped == []


def test_what_cannot_be_checked_is_said() -> None:
    sbom = read_sbom(
        cyclonedx(
            library("pkg:npm/none"),
            library("pkg:deb/debian/openssl@3"),
            {"name": "firmware", "group": "acme", "version": "7"},
            library("pkg:npm/%40Acme/secret@1"),
            library("pkg:npm/tool@1", scope="excluded"),
            {"type": "file", "name": "readme"},
        ),
        private_prefixes=("@acme/",),
    )

    assert sbom.components == []
    assert set(sbom.skipped) == {
        Skipped("none", "", Reason.NO_VERSION),
        Skipped("debian/openssl", "3", Reason.NOT_COVERED),
        Skipped("acme/firmware", "7", Reason.NO_PURL),
        Skipped("@Acme/secret", "1", Reason.PRIVATE),
    }


def test_spdx_packages_are_read_but_the_product() -> None:
    reference = {"referenceType": "purl", "referenceLocator": "pkg:pypi/jinja2@2.4.1"}
    document = {
        "spdxVersion": "SPDX-2.3",
        "packages": [
            {"SPDXID": "SPDXRef-root", "name": "product", "versionInfo": "1"},
            {"SPDXID": "SPDXRef-a", "name": "Jinja2", "externalRefs": [reference]},
            {"SPDXID": "SPDXRef-b", "name": "unknown", "versionInfo": "3"},
        ],
        "relationships": [
            {"relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-root"}
        ],
    }

    sbom = read_sbom(json.dumps(document).encode())

    assert sbom.format == "SPDX 2.3"
    assert [item.purl for item in sbom.components] == ["pkg:pypi/jinja2@2.4.1"]
    assert sbom.skipped == [Skipped("unknown", "3", Reason.NO_PURL)]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "invalid_json"),
        (b"\xff\xfe\x00", "invalid_json"),
        (b"<bom/>", "invalid_json"),
        (b"[" * 200_000, "invalid_json"),
        (b'{"a":' * 200_000, "invalid_json"),
        (b'{"a": NaN}', "invalid_json"),
        (b'{"a": ' + b"9" * 5000 + b"}", "invalid_json"),
        (b"[]", "unknown_format"),
        (b"{}", "unknown_format"),
        (b'{"spdxVersion": 3}', "unknown_format"),
        (b'{"spdxVersion": "SPDX-2.3", "documentDescribes": 1}', "empty"),
        (b'{"@context": "https://spdx.org/rdf/3.0.1/"}', "unknown_format"),
        (cyclonedx(), "empty"),
        (b'{"bomFormat": "CycloneDX", "components": {"a": 1}}', "empty"),
        (b" " * (MAX_BYTES + 1), "too_large"),
        (cyclonedx(*[{"name": "a"}] * (MAX_COMPONENTS + 1)), "too_many"),
    ],
)
def test_a_bad_file_is_refused_with_a_reason(content: bytes, code: str) -> None:
    with pytest.raises(SbomError) as refused:
        read_sbom(content)

    assert refused.value.code == code


def test_values_of_another_type_are_ignored() -> None:
    sbom = read_sbom(
        cyclonedx(
            1,
            None,
            {"name": 3, "version": [], "purl": {"a": 1}, "components": "x"},
            {"name": "nul\x00 \ud800<b>", "version": "1\n2"},
        )
    )

    assert sbom.skipped == [
        Skipped("?", "", Reason.NO_PURL),
        Skipped("nul <b>", "12", Reason.NO_PURL),
    ]


def test_a_large_file_is_read() -> None:
    names = (library(f"pkg:npm/p{index}@1.0.0") for index in range(MAX_COMPONENTS))

    assert len(read_sbom(cyclonedx(*names)).components) == MAX_COMPONENTS

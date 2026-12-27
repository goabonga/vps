# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

import copy
import hashlib
import io

import documents
import pytest
from pypdf import PdfReader

SAMPLE = documents.HOME / "tests" / "sample"
SOURCE = {"commit": "0" * 40, "edition": "sample-v0.1.0", "timestamp": "1700000000"}


@pytest.fixture
def entry() -> dict:
    return copy.deepcopy(documents.register(SAMPLE)["documents"][0])


def test_every_register_is_coherent():
    assert [error for directory in documents.packages().values() for error in documents.check(directory)] == []


@pytest.mark.parametrize(
    "change",
    [
        {"id": "POL-1"},
        {"state": "validated"},
        {"classification": "secret"},
        {"otherwise": "secret"},
        {"classification": "confidential", "otherwise": "public"},
        {"version": "1"},
        {"date": "2026-02-30"},
        {"next_review": "2026-12-24"},
        {"history": []},
        {"version": "0.2"},
        {"date": "2026-12-23"},
        {"approver": "Somebody"},
        {"state": "approved"},
        {"state": "approved", "approver": "Somebody", "approved_on": "2026-12-24"},
    ],
)
def test_a_wrong_entry_is_refused(entry, change):
    assert documents.check_document(entry) == []
    assert documents.check_document(entry | change)


def test_an_approved_document_is_accepted(entry):
    entry |= {"state": "approved", "approver": "Sample", "approved_on": "2026-12-24"}
    entry["version"] = entry["history"][-1]["version"] = "1.0"
    assert documents.check_document(entry) == []


def test_the_revision_of_an_approved_document_waits_for_a_new_approval(entry):
    entry["version"] = "1.1"
    entry["history"].append(entry["history"][0] | {"version": "1.1"})
    assert documents.check_document(entry) == [
        "a document that was never approved has a version 0.x"
    ]
    entry["history"].insert(1, entry["history"][0] | {"version": "1.0"})
    assert documents.check_document(entry) == []


def test_a_file_out_of_the_register_is_refused(tmp_path):
    package = tmp_path / "package"
    (package / "documents").mkdir(parents=True)
    register = (SAMPLE / "register.yaml").read_text()
    (package / "register.yaml").write_text(register)
    (package / "documents" / "ISMS-TST-02.typ").write_text("")
    errors = documents.check(package)
    assert errors == [
        "ISMS-TST-01: no file",
        "ISMS-TST-02: a file, but not in the register",
    ]


def test_the_format_is_reproducible_and_marked(tmp_path):
    first, second = tmp_path / "1.pdf", tmp_path / "2.pdf"
    for target in (first, second):
        documents.compile_pdf(SAMPLE / "documents" / "ISMS-TST-01.typ", target, SOURCE)
    content = first.read_bytes()
    assert hashlib.sha256(content).digest() == hashlib.sha256(second.read_bytes()).digest()
    pdf = PdfReader(io.BytesIO(content))
    assert b"pdfaid" in pdf.trailer["/Root"]["/Metadata"].get_data()
    assert pdf.trailer["/Root"]["/MarkInfo"]["/Marked"]
    assert pdf.trailer["/Root"]["/Lang"] == "en-GB"
    assert pdf.metadata.title == "ISMS-TST-01 - Sample document"
    for page in pdf.pages:
        text = page.extract_text().replace("\xa0", " ")
        assert "TO BE APPROVED" in text
        assert "version 0.1" in text
        assert "24 December 2026" in text
        assert "Classification: public" in text
    first_page = " ".join(pdf.pages[0].extract_text().split())
    assert "0" * 40 in first_page
    assert "it would otherwise be confidential" in first_page

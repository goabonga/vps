# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""The whole approval, on a copy of the repository, with a throwaway key and a local clock."""

import http.server
import os
import pty
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import documents
import pytest
import tools

PASSWORDLESS = """
%no-protection
Key-Type: eddsa
Key-Curve: ed25519
Name-Real: Throwaway key of a test
Expire-Date: 1d
%commit
"""
OPENSSL = """
[req]
distinguished_name = name
[name]
[tsa]
default_tsa = clock
[clock]
serial = {directory}/serial
default_policy = 1.2.3.4.1
digests = sha256
signer_digest = sha256
accuracy = secs:1
ess_cert_id_alg = sha256
"""

COMPONENT = """
[components.sample]
paths = ["isms/sample/**"]
bump_files = [{ file = "isms/sample/register.yaml", key = "edition" }]
changelog = "isms/sample/CHANGELOG.md"
"""


@pytest.fixture
def gnupg(tmp_path, monkeypatch):
    """A key ring of its own: the one of the user is never read."""
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("GNUPGHOME", str(home))
    subprocess.run(
        ["gpg", "--batch", "--quiet", "--gen-key"], input=PASSWORDLESS, text=True, check=True
    )
    keys = subprocess.run(
        ["gpg", "--list-secret-keys", "--with-colons"], capture_output=True, text=True, check=True
    ).stdout
    yield next(line.split(":")[4] for line in keys.splitlines() if line.startswith("sec"))
    subprocess.run(["gpgconf", "--kill", "all"], check=True)


@pytest.fixture
def clock(tmp_path):
    """A time stamping authority on this computer. Gives its address and its root."""
    directory = tmp_path / "clock"
    directory.mkdir()
    (directory / "serial").write_text("01\n")
    (directory / "openssl.cnf").write_text(OPENSSL.format(directory=directory))
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
         "-nodes", "-days", "1", "-subj", "/CN=Clock of a test", "-keyout", "key.pem",
         "-out", "root.pem", "-config", "openssl.cnf",
         "-addext", "extendedKeyUsage=critical,timeStamping"],
        cwd=directory, check=True, capture_output=True,
    )  # fmt: skip

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            query = self.rfile.read(int(self.headers["Content-Length"]))
            (directory / "query").write_bytes(query)
            subprocess.run(
                ["openssl", "ts", "-reply", "-config", "openssl.cnf", "-queryfile", "query",
                 "-signer", "root.pem", "-inkey", "key.pem", "-out", "reply"],
                cwd=directory, check=True, capture_output=True,
            )  # fmt: skip
            self.send_response(200)
            self.end_headers()
            self.wfile.write((directory / "reply").read_bytes())

        def log_message(self, *arguments):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", directory / "root.pem"
    server.shutdown()


@pytest.fixture
def copy(tmp_path, gnupg, clock, monkeypatch):
    """The chain with one package, in a repository of its own."""
    monkeypatch.setenv("ISMS_TOOLS", str(tools.install().parent))
    target = tmp_path / "copy"
    home = target / "isms"
    home.mkdir(parents=True)
    for name in ("lib", "scripts"):
        shutil.copytree(documents.HOME / name, home / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("multicz.toml", ".gitignore"):
        shutil.copy(documents.ROOT / name, target)
    configuration = target / "multicz.toml"
    configuration.write_text(configuration.read_text().split("[[component.path]]")[0] + COMPONENT)
    shutil.copytree(documents.HOME / "tests" / "sample", home / "sample")
    source = home / "sample" / "documents" / "ISMS-TST-01.typ"
    source.write_text(source.read_text().replace("/isms/tests/sample/", "/isms/sample/"))
    register = home / "sample" / "register.yaml"
    register.write_text(register.read_text() + "edition: 0.1.0\n")
    toolchain = (documents.HOME / "toolchain.yaml").read_text()
    assert "http://timestamp.sectigo.com\n" in toolchain
    (home / "toolchain.yaml").write_text(toolchain.replace("http://timestamp.sectigo.com\n", clock[0] + "\n"))
    (target / "inventories").mkdir()
    shutil.copy(documents.ROOT / "inventories" / "signing-key.asc", target / "inventories")
    git(target, "init", "--quiet", "--initial-branch", "main")
    for key, value in {
        "user.name": "Test",
        "user.email": "test@example.invalid",
        "user.signingkey": gnupg,
        "commit.gpgsign": "true",
    }.items():
        git(target, "config", key, value)
    commit(target, "chore: start")
    git(target, "tag", "sample-v0.1.0")
    return target


def git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=repository, check=True, capture_output=True, text=True
    ).stdout


def commit(repository: Path, message: str) -> None:
    git(repository, "add", ".")
    git(repository, "commit", "--quiet", "-m", message)


def in_terminal(repository: Path, answers: str, *arguments: str) -> tuple[int, str]:
    """Runs a command as a person does, with a terminal."""
    ours, theirs = pty.openpty()
    process = subprocess.Popen(
        [sys.executable, "isms/scripts/approval.py", *arguments],
        cwd=repository, stdin=theirs, stdout=theirs, stderr=theirs,
    )  # fmt: skip
    os.close(theirs)
    os.write(ours, answers.encode())
    output = b""
    while True:
        try:
            read = os.read(ours, 4096)
        except OSError:
            break
        output += read
    os.close(ours)
    return process.wait(), output.decode()


def approve(repository: Path, answers: str = "Test Person\nI approve\n") -> tuple[int, str]:
    return in_terminal(repository, answers, "approve", "sample")


def sign(repository: Path, version: str, key: str, answers: str = "I approve\n") -> tuple[int, str]:
    return in_terminal(repository, answers, "sign", "sample", version, "--key", key)


def verify(repository: Path, *arguments: str) -> subprocess.CompletedProcess:
    command = [sys.executable, "isms/scripts/approval.py", "verify", "sample", "1.0.0", *arguments]
    return subprocess.run(command, cwd=repository, capture_output=True, text=True)


def release(repository: Path) -> None:
    """What the pipelines do once the approval is merged."""
    multicz = Path(sys.executable).parent / "multicz"
    command = [multicz, "bump", "--component", "sample", "--commit", "--tag"]
    subprocess.run(command, cwd=repository, check=True, capture_output=True)


def complete(repository: Path) -> None:
    source = repository / "isms" / "sample" / "documents" / "ISMS-TST-01.typ"
    lines = source.read_text().splitlines(keepends=True)
    source.write_text("".join(line for line in lines if not line.startswith(("#todo", "#to-val"))))
    commit(repository, "fix(isms): complete the document")


@pytest.mark.parametrize("arguments", [("approve", "sample"), ("sign", "sample", "0.1.0", "--key", "any")])
def test_nothing_is_approved_nor_signed_without_a_person(copy, arguments):
    command = [sys.executable, "isms/scripts/approval.py", *arguments]
    done = subprocess.run(command, cwd=copy, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert done.returncode != 0
    assert "needs a person" in done.stderr


def test_what_is_not_completed_is_not_approved(copy):
    status, output = approve(copy, "")
    assert status != 0
    assert "ISMS-TST-01-v0.1.pdf: 2" in output


@pytest.mark.parametrize("mark", ["#todo[a value]", "#to-validate[a choice]"])
def test_a_single_mark_is_enough_to_refuse(copy, mark):
    complete(copy)
    source = copy / "isms" / "sample" / "documents" / "ISMS-TST-01.typ"
    source.write_text(source.read_text() + f"\n{mark}\n")
    commit(copy, "fix(isms): leave one mark")
    before = git(copy, "rev-parse", "HEAD")
    status, output = approve(copy)
    assert status != 0
    assert "ISMS-TST-01-v0.1.pdf: 1" in output
    assert git(copy, "rev-parse", "HEAD") == before


def test_another_answer_approves_nothing(copy):
    complete(copy)
    before = git(copy, "rev-parse", "HEAD")
    status, output = approve(copy, "Test Person\nyes\n")
    assert status != 0
    assert "Nothing was approved" in output
    assert git(copy, "rev-parse", "HEAD") == before


def test_a_version_that_is_not_approved_is_not_signed(copy, gnupg):
    status, output = sign(copy, "0.1.0", gnupg)
    assert status != 0
    assert "Not approved in this version: ISMS-TST-01" in output


def test_an_approval_is_released_then_signed_and_can_be_verified(copy, clock, gnupg):
    complete(copy)
    status, output = approve(copy)
    assert status == 0, output
    entry = documents.register(copy / "isms" / "sample")["documents"][0]
    assert (entry["state"], entry["version"], entry["approver"]) == ("approved", "1.0", "Test Person")
    assert documents.check(copy / "isms" / "sample") == []
    assert git(copy, "status", "--porcelain") == ""

    release(copy)
    assert git(copy, "tag").split() == ["sample-v0.1.0", "sample-v1.0.0"]

    status, output = sign(copy, "1.0.0", gnupg, "yes\n")
    assert status != 0
    assert not (copy / "isms" / "signatures").exists()
    status, output = sign(copy, "1.0.0", gnupg)
    assert status == 0, output

    done = verify(copy, "--authority", str(clock[1]))
    assert done.returncode == 0, done.stderr
    assert '"signature": "valid"' in done.stdout

    # A key of the pipelines proves nothing about the owner.
    public = copy / "inventories" / "signing-key.asc"
    key = subprocess.run(["gpg", "--armor", "--export", gnupg], capture_output=True, check=True).stdout
    kept = public.read_bytes()
    public.write_bytes(key)
    assert "key of the pipelines" in verify(copy).stderr
    shutil.rmtree(copy / "isms" / "signatures")
    status, output = sign(copy, "1.0.0", gnupg)
    assert status != 0
    assert "The pipelines sign with this key" in output
    public.write_bytes(kept)

    assert sign(copy, "1.0.0", gnupg)[0] == 0
    sums = copy / "isms" / "signatures" / "sample-v1.0.0" / "SHA256SUMS"
    sums.write_text(sums.read_text().replace("a", "b"))
    assert verify(copy).returncode != 0

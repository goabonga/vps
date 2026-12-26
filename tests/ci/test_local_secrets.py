# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/local-secrets.py, with false secrets, homes, keyrings and stores made for them. They need no host."""

import base64
import io
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import pytest
from conftest import PASSPHRASE

ROOT = Path(__file__).resolve().parents[2]
SERVER = "server.example.invalid"
SHARE = ".local/share/goabonga-vps"
OPENBAO = "production/openbao/seal.key"
SIGNING_KEY = "production/signing-key.asc"
KNOWN_HOSTS = "production/ssh/known_hosts"
VPN = "production/vpn.tar"

# Answers as somebody who types the passphrase of the file next to it, and counts the questions.
PINENTRY = """#!/bin/sh
echo OK
while read -r command _; do
  case $command in
    GETPIN) echo asked >> "$0.log"; echo "D $(cat "$0.passphrase")"; echo OK ;;
    BYE) echo OK; exit ;;
    *) echo OK ;;
  esac
done
"""


def false_secret():
    """Bytes that no text can hold, with several lines and no end of line."""
    return b"\x00\xff\r\n" + secrets.token_hex(16).encode() + b"\n\n" + secrets.token_bytes(16)


class Computer:
    """A home, a keyring that a false pinentry unlocks, and a clone of the repository."""

    def __init__(self, directory, gnupg, public_key):
        self.home, self.repository, self.temporary = (directory / name for name in ("home", "repository", "temporary"))
        self.pinentry = Path(gnupg) / "pinentry"
        self.secrets = []
        for path in (self.home, self.temporary, self.repository / "scripts", self.repository / "infra", self.repository / "inventories"):
            path.mkdir(parents=True)
        for name in ("local-secrets.py", "backup.py", "openbao.py"):
            shutil.copy(ROOT / "scripts" / name, self.repository / "scripts" / name)
        for name in ("production", "development"):
            (self.repository / "kubernetes/environments" / name).mkdir(parents=True)
        (self.repository / "inventories/signing-key.asc").write_text(public_key)
        self.pinentry.write_text(PINENTRY)
        self.pinentry.chmod(0o700)
        self.types(PASSPHRASE)
        (Path(gnupg) / "gpg-agent.conf").write_text(f"pinentry-program {self.pinentry}\ns2k-count 65536\n")
        kept = {name: value for name, value in os.environ.items() if not name.startswith("PASSWORD_STORE_")}
        self.environment = kept | {
            "HOME": str(self.home),
            "GNUPGHOME": str(gnupg),
            "PASSWORD_STORE_DIR": str(self.home / "store"),
            "TMPDIR": str(self.temporary),
            "VPS_HOST": SERVER,
        }
        self.command("gpgconf", "--kill", "gpg-agent")

    def types(self, passphrase):
        Path(f"{self.pinentry}.passphrase").write_text(passphrase)

    def asked(self):
        log = Path(f"{self.pinentry}.log")
        return len(log.read_text().splitlines()) if log.exists() else 0

    def command(self, *command, content=None):
        return subprocess.run(command, env=self.environment, input=content, capture_output=True, check=True).stdout

    def run(self, *arguments, code=0):
        """What the script says, in which there is never a secret."""
        script = self.repository / "scripts/local-secrets.py"
        done = subprocess.run([script, *arguments], env=self.environment, capture_output=True, stdin=subprocess.DEVNULL, check=False)
        output = done.stdout + done.stderr
        for secret in self.secrets:
            for part in (secret, *(line for line in secret.splitlines() if len(line) > 8)):
                assert part not in output and base64.b64encode(part) not in output and part.hex().encode() not in output
        assert done.returncode == code, output.decode(errors="replace")
        assert not list(self.temporary.iterdir())
        return output.decode()

    def path(self, name):
        environment, program, file = name.split("/")
        if program == "infra":
            return self.repository / "infra/.env"
        return self.home / ".ssh" / file if program == "ssh" else self.home / SHARE / program / environment / file

    def write(self, name, content):
        path = self.path(name)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o644 if name.endswith((".pub", "known_hosts")) else 0o600)
        self.secrets.append(content)

    def files(self):
        """Every file of this computer, but the ones of the store of pass, with its mode."""
        found = (path for top in (self.home, self.repository / "infra") for path in top.rglob("*") if path.is_file())
        return {path: (path.stat().st_mode & 0o777, path.read_bytes()) for path in found if not path.is_relative_to(self.home / "store")}

    def signing_keys(self):
        return re.findall(r"^sec:.*?^fpr:+(\w+):", self.command("gpg", "--with-colons", "--list-secret-keys").decode(), re.M | re.S)

    def encrypt(self, content, *how):
        """What somebody else may have written on the stick."""
        how = how or ("--symmetric",)
        unlock = ("--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}", "--trust-model=always")
        file = self.home.parent / "hostile.tar.gpg"
        file.write_bytes(self.command("gpg", *unlock, *how, content=content))
        return file


FILES = [
    "production/infra/env",
    "production/ssh/ovh_vps",
    "production/ssh/ovh_vps.pub",
    "production/step-ca/root.crt",
    "production/step-ca/root.key",
    OPENBAO,
    "production/openbao/recovery.key",
    "production/backup/postgresql.crt",
    "production/backup/postgresql.key",
    "production/backup/storage.json",
    "development/step-ca/root.key",
]


def host_key():
    return "ssh-ed25519 " + base64.b64encode(secrets.token_bytes(48)).decode()


@pytest.fixture
def owner(tmp_path, keyring):
    """The computer of the owner, with everything."""
    gnupg = keyring.environment["GNUPGHOME"]
    public = subprocess.run(["gpg", "--armor", "--export"], env=keyring.environment, capture_output=True, text=True, check=True).stdout
    computer = Computer(tmp_path / "owner", gnupg, public)
    for name in FILES:
        computer.write(name, false_secret())
    computer.secrets += [line.encode() for line in keyring.key.splitlines() if len(line) > 40]
    lines = f"other.example.invalid {host_key()}\n{SERVER} {host_key()}\n"
    (computer.home / ".ssh/known_hosts").write_text(lines)
    # As many distributions do.
    computer.command("ssh-keygen", "-H", "-f", str(computer.home / ".ssh/known_hosts"))
    (computer.home / ".ssh/known_hosts.old").unlink()
    return computer


@pytest.fixture
def new(tmp_path, owner):
    """An empty computer, with a clone of the repository."""
    with tempfile.TemporaryDirectory(dir="/tmp") as gnupg:
        computer = Computer(tmp_path / "new", gnupg, (owner.repository / "inventories/signing-key.asc").read_text())
        computer.secrets = owner.secrets
        yield computer
        computer.command("gpgconf", "--kill", "gpg-agent")


@pytest.fixture
def stick(tmp_path):
    (tmp_path / "stick").mkdir()
    return tmp_path / "stick"


@pytest.fixture
def copy(owner, stick):
    """The only file that an export leaves."""
    owner.run("export", str(stick))
    (file,) = stick.iterdir()
    return file


@pytest.fixture
def store(owner):
    """The store of pass of the owner, whose key is not the one that signs."""
    unlock = ("--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}")
    owner.command("gpg", *unlock, "--quick-generate-key", "reader@example.com", "future-default", "default", "never")
    owner.command("pass", "init", "reader@example.com")
    return owner.home / "store"


def archive(*members):
    """A tar of (name, type) or (name, content)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as opened:
        for name, what in members:
            member = tarfile.TarInfo(name)
            if isinstance(what, bytes) and len(what) > 1:
                member.size = len(what)
                opened.addfile(member, io.BytesIO(what))
            else:
                member.type, member.linkname = what, "/etc/passwd"
                opened.addfile(member)
    return buffer.getvalue()


def assert_same(owner, new):
    for name in FILES:
        assert new.path(name).read_bytes() == owner.path(name).read_bytes()
        assert new.path(name).stat().st_mode & 0o777 == (0o644 if name.endswith(".pub") else 0o600)
        if "/infra/" not in name:
            assert new.path(name).parent.stat().st_mode & 0o777 == 0o700
    found = new.command("ssh-keygen", "-F", SERVER, "-f", str(new.home / ".ssh/known_hosts")).decode()
    assert found.split()[-1] in owner.command("ssh-keygen", "-F", SERVER, "-f", str(owner.home / ".ssh/known_hosts")).decode()
    assert "other.example.invalid" not in (new.home / ".ssh/known_hosts").read_text()


# ---- A USB stick ------------------------------------------------------------------------


def test_a_copy_goes_to_a_new_computer(owner, new, copy):
    assert re.fullmatch(r"goabonga-vps-\d{4}-\d\d-\d\dT\d{6}Z\.tar\.gpg", copy.name)
    assert copy.stat().st_mode & 0o777 == 0o600
    before = owner.files()
    assert "holds the same" in owner.run("check", str(copy))
    assert owner.files() == before

    new.run("import", str(copy))
    assert_same(owner, new)
    assert set(new.signing_keys()) == set(owner.signing_keys())
    # The key is protected as before.
    assert new.command("gpg", "--sign", content=b"signed")

    before = new.files()
    assert "written" not in new.run("import", str(copy))
    assert new.files() == before
    assert "holds the same" in new.run("check", str(copy))


def test_nothing_is_in_clear_on_the_stick(owner, copy):
    content = copy.read_bytes()
    for secret in owner.secrets:
        assert secret not in content
    for name in (OPENBAO.encode(), b"ustar", SERVER.encode()):
        assert name not in content
    packets = owner.command("gpg", "--list-packets", str(copy)).decode()
    # AES-256, a salted and iterated SHA-512, and a code against any change.
    assert "cipher 9" in packets and "s2k 3, hash 10" in packets and "count 65011712" in packets


def test_the_passphrase_is_asked_each_time(owner, stick):
    owner.run("export", str(stick), "--without", SIGNING_KEY)
    asked = owner.asked()
    # To encrypt, then to check what is written. gpg may ask to repeat it.
    assert asked >= 2
    owner.run("check", str(next(stick.iterdir())), "--without", SIGNING_KEY)
    assert owner.asked() == asked + 1


def test_the_copy_opens_without_the_script(owner, copy, tmp_path):
    (tmp_path / "opened").mkdir()
    clear = owner.command("gpg", "--decrypt", str(copy))
    subprocess.run(["tar", "-x", "-C", tmp_path / "opened"], input=clear, check=True)
    assert (tmp_path / "opened" / OPENBAO).read_bytes() == owner.path(OPENBAO).read_bytes()
    assert f"{OPENBAO}  ->  ~/{SHARE}/openbao/production/seal.key" in (tmp_path / "opened/README").read_text()


def test_a_wrong_passphrase_changes_nothing(new, copy):
    new.types("another one")
    assert "the passphrase is wrong" in new.run("import", str(copy), code=1)
    assert not new.files()


def test_a_copy_that_does_not_open_again_is_not_kept(owner, stick):
    # The passphrase changes after the first questions, as a typing mistake would.
    script = PINENTRY.replace("GETPIN) ", 'GETPIN) [ "$(wc -l < "$0.log")" -lt "$(cat "$0.good")" ] || echo wrong > "$0.passphrase"; ')
    Path(f"{owner.pinentry}.log").write_text("")
    owner.run("export", str(stick), "--without", SIGNING_KEY)
    questions = owner.asked() - 1
    next(stick.iterdir()).unlink()
    owner.pinentry.write_text(script)
    Path(f"{owner.pinentry}.log").write_text("")
    Path(f"{owner.pinentry}.good").write_text(str(questions))
    assert "does not open" in owner.run("export", str(stick), "--without", SIGNING_KEY, code=1)
    assert not list(stick.iterdir())


def damages(content):
    middle = len(content) // 2
    return {
        "cut": content[:middle],
        "last byte lost": content[:-1],
        "changed": content[:middle] + bytes([content[middle] ^ 1]) + content[middle + 1 :],
        "empty": b"",
        "not a copy": b"a text\n",
    }


def test_a_damaged_copy_changes_nothing(new, copy):
    for what, content in damages(copy.read_bytes()).items():
        copy.write_bytes(content)
        assert "does not open" in new.run("import", str(copy), code=1), what
        assert not new.files(), what


HOSTILE = [
    [("../../.bashrc", b"hostile")],
    [("/etc/cron.d/hostile", b"hostile")],
    [("production/openbao/../openbao/seal.key", b"hostile")],
    [("production/other", b"hostile")],
    [("production/openbao", tarfile.DIRTYPE)],
    [(OPENBAO, tarfile.SYMTYPE)],
    [(OPENBAO, tarfile.LNKTYPE)],
    [(OPENBAO, tarfile.FIFOTYPE)],
    [(OPENBAO, tarfile.CHRTYPE)],
    [(OPENBAO, b"first"), (OPENBAO, b"second")],
    [(SIGNING_KEY, b"not a key")],
    [(KNOWN_HOSTS, b"* ssh-ed25519 AAAA\n")],
    [(KNOWN_HOSTS, f"{SERVER} ssh-ed25519 AAAA\nother.example.invalid ssh-ed25519 AAAA\n".encode())],
]


def test_a_hostile_archive_writes_nothing(new):
    for members in HOSTILE:
        # What comes before is good, and must not be written either.
        file = new.encrypt(archive(("production/infra/env", b"good"), *members))
        assert "refused" in new.run("import", str(file), code=1), members
        assert not new.files() and not new.signing_keys(), members


def test_what_is_not_an_archive_is_refused(new):
    assert "refused" in new.run("import", str(new.encrypt(b"a text, which is long enough" * 100)), code=1)


def test_only_a_passphrase_makes_a_copy(owner, store):
    """Anybody can write a file without encryption, or encrypt one for a public key."""
    content = archive((OPENBAO, b"hostile"))
    before = owner.files()
    for how in (["--store"], ["--encrypt", "--recipient=reader@example.com"], ["--encrypt", "--symmetric", "--recipient=reader@example.com"]):
        assert "not encrypted with a passphrase" in owner.run("import", str(owner.encrypt(content, *how)), "--replace", code=1)
    assert owner.files() == before


def test_another_signing_key_is_refused(owner, new, tmp_path):
    unlock = ("--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}")
    owner.command("gpg", *unlock, "--quick-generate-key", "stranger@example.com", "ed25519", "sign", "never")
    # Next to the good one.
    both = owner.command("gpg", *unlock, "--armor", "--export-secret-keys")
    assert "is not a key of" in new.run("import", str(new.encrypt(archive((SIGNING_KEY, both)))), code=1)
    assert not new.signing_keys()


def test_the_other_keys_of_the_keyring_are_not_taken(owner, store, new, copy):
    new.run("import", str(copy))
    assert len(owner.signing_keys()) == 2
    assert len(new.signing_keys()) == 1


def test_the_stick_must_be_there(owner, tmp_path):
    assert "is not a directory" in owner.run("export", str(tmp_path / "nothing"), code=1)
    assert "out of the repository" in owner.run("export", str(owner.repository / "infra"), code=1)


# ---- What is already there --------------------------------------------------------------


def test_a_different_file_is_only_replaced_on_demand(owner, new, copy):
    mine = false_secret()
    new.write(OPENBAO, mine)
    other = f"other.example.invalid {host_key()}\n"
    new.write(KNOWN_HOSTS, f"{SERVER} {host_key()}\n{other}".encode())
    before = new.files()
    output = new.run("import", str(copy), code=1)
    assert f"different   {OPENBAO}" in output and f"different   {KNOWN_HOSTS}" in output
    assert new.files() == before
    assert "are not the same" in new.run("check", str(copy), code=3)
    assert new.files() == before

    new.run("import", str(copy), "--replace")
    known = new.home / ".ssh/known_hosts"
    assert known.read_text().startswith(other)
    known.write_text(known.read_text().removeprefix(other))
    assert_same(owner, new)
    (previous,) = (new.home / SHARE / "replaced").iterdir()
    assert (previous / OPENBAO).read_bytes() == mine
    assert (previous / OPENBAO).stat().st_mode & 0o777 == 0o600
    assert other in (previous / KNOWN_HOSTS).read_text()


def test_a_link_is_not_followed(owner, new, copy, tmp_path):
    (tmp_path / "elsewhere").write_text("untouched")
    new.path(OPENBAO).parent.mkdir(parents=True)
    new.path(OPENBAO).symlink_to(tmp_path / "elsewhere")
    assert "is not a plain file" in new.run("import", str(copy), "--replace", code=1)
    assert (tmp_path / "elsewhere").read_text() == "untouched"
    assert not new.path("production/infra/env").exists()


def test_a_mode_that_is_too_open_is_closed(owner, new, copy):
    new.run("import", str(copy))
    new.path(OPENBAO).chmod(0o644)
    assert "its mode is 644, and should be 600" in new.run("list")
    assert f"closed      {OPENBAO}" in new.run("import", str(copy))
    assert new.path(OPENBAO).stat().st_mode & 0o777 == 0o600


def test_an_import_that_stops_says_what_it_did_and_goes_on(owner, new, copy):
    closed = new.path(OPENBAO).parent
    closed.mkdir(parents=True)
    closed.chmod(0o500)
    output = new.run("import", str(copy), code=1)
    assert "production/openbao/recovery.key is not written (Permission denied)" in output
    assert "Before it: " in output and "production/infra/env" in output
    assert new.path("production/infra/env").exists()
    assert not [path for path in new.files() if re.search(r"\.[0-9a-f]{8}$", path.name)]
    closed.chmod(0o700)
    new.run("import", str(copy))
    assert_same(owner, new)


# ---- What is missing --------------------------------------------------------------------


def test_the_list_reads_no_secret(owner):
    output = owner.run("list")
    assert f"ready       {OPENBAO}: ~/{SHARE}/openbao/production/seal.key" in output
    assert "missing     production/ssh/ovh_vps.ci: optional" in output
    assert f"not taken   {VPN}" in output
    assert not owner.asked()


def test_a_missing_item_is_named_and_the_others_are_copied(owner, new, stick):
    owner.path(OPENBAO).rename(owner.path(OPENBAO).with_name("seal.key.old"))
    owner.path("development/step-ca/root.key").unlink()
    for command in (["list"], ["export", str(stick)]):
        output = owner.run(*command, code=3)
        assert f"MISSING     {OPENBAO}" in output
        assert "missing     development/step-ca/root.key" in output
        # A key that was moved away is not forgotten in silence.
        assert "seal.key.old: not in the inventory" in output
    (file,) = stick.iterdir()
    assert f"NOT IN COPY {OPENBAO}" in new.run("import", str(file), code=3)
    assert new.path("production/backup/postgresql.key").exists()


def test_the_server_must_be_named(owner, monkeypatch):
    del owner.environment["VPS_HOST"]
    assert f"missing     {KNOWN_HOSTS}: set VPS_HOST" in owner.run("list")
    owner.environment["VPS_HOST"] = "-oProxyCommand=hostile"
    assert "VPS_HOST is not a name" in owner.run("list", code=1)


def test_an_item_is_left_out_on_demand(owner, new, stick):
    owner.run("export", str(stick), "--without", "development", "--without", SIGNING_KEY)
    (file,) = stick.iterdir()
    new.run("import", str(file), code=3)
    assert not new.signing_keys() and not new.path("development/step-ca/root.key").exists()
    owner.run("list", "--without", "production/open", code=2)


# ---- The VPN ----------------------------------------------------------------------------


def false_ssh(computer, content):
    """An ssh that gives what the server would, and keeps its arguments."""
    directory = computer.home.parent / "bin"
    directory.mkdir(exist_ok=True)
    (directory / "answer").write_bytes(content)
    (directory / "ssh").write_text(f'#!/bin/sh\necho "$@" > {directory}/called\ncat {directory}/answer\n')
    (directory / "ssh").chmod(0o700)
    computer.environment["PATH"] = f"{directory}:{os.environ['PATH']}"
    return directory / "called"


def test_the_vpn_is_only_taken_on_demand(owner, new, stick):
    secret = false_secret()
    vpn = archive(("goabonga-vps/settings.json", b"{}"), ("goabonga-vps/ca.key", secret))
    owner.secrets.append(secret)
    called = false_ssh(owner, vpn)
    owner.run("list")
    assert not called.exists()
    owner.run("export", str(stick), "--vpn")
    assert f"ubuntu@{SERVER} sudo tar -C /etc/openvpn --sort=name -c goabonga-vps" in called.read_text()
    assert not [path for path, (_, content) in owner.files().items() if secret in content]
    (file,) = stick.iterdir()
    assert f"in copy     {VPN}" in owner.run("check", str(file))
    # It belongs to the server.
    assert f"left        {VPN}" in new.run("import", str(file))
    assert not [path for path, (_, content) in new.files().items() if secret in content]


def test_a_wrong_answer_of_the_server_stops_the_copy(owner, stick):
    for answer in (b"", b"sudo: a password is required\n", archive(("goabonga-vps/other", b"content"))):
        false_ssh(owner, answer)
        assert "did not give the files of the VPN" in owner.run("export", str(stick), "--vpn", code=1)
    assert not list(stick.iterdir())


# ---- pass -------------------------------------------------------------------------------

# Each entry takes a moment, and one test looks at all of them.
FEW = [f"--without={name}" for name in ("development", "production/infra", "production/ssh", "production/step-ca", "production/backup", SIGNING_KEY)]



def give_store(owner, new):
    """The new computer gets the store and the key that opens it, which are not in the copy."""
    shutil.copytree(owner.home / "store", new.home / "store")
    unlock = ("--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}")
    key = owner.command("gpg", *unlock, "--export-secret-keys", "reader@example.com")
    new.command("gpg", "--batch", "--import", content=key)


def test_pass_keeps_every_byte(owner, new, store):
    output = owner.run("export", "pass")
    assert "Only these keys open them" in output
    for name in FILES:
        assert owner.command("pass", "show", f"goabonga-vps/{name}") == owner.path(name).read_bytes()
    for file in store.rglob("*.gpg"):
        assert not [secret for secret in owner.secrets if secret in file.read_bytes()]
    assert "holds the same" in owner.run("check", "pass")
    assert "written" not in owner.run("export", "pass")

    give_store(owner, new)
    new.run("import", "pass")
    assert_same(owner, new)
    assert "written" not in new.run("import", "pass")


def test_a_different_entry_is_only_replaced_on_demand(owner, store):
    owner.run("export", "pass", *FEW)
    old, name = owner.path(OPENBAO).read_bytes(), f"goabonga-vps/{OPENBAO}"
    owner.write(OPENBAO, false_secret())
    assert f"different   {OPENBAO}" in owner.run("check", "pass", *FEW, code=3)
    assert "nothing is written" in owner.run("export", "pass", *FEW, code=1)
    assert owner.command("pass", "show", name) == old
    owner.run("export", "pass", "--replace", *FEW)
    assert owner.command("pass", "show", name) == owner.path(OPENBAO).read_bytes()
    (previous,) = (store / "goabonga-vps/replaced").iterdir()
    assert owner.command("pass", "show", f"goabonga-vps/replaced/{previous.name}/{OPENBAO}") == old


def test_the_key_that_opens_pass_is_not_only_in_pass(owner, store):
    """When the key that signs is the one of pass, only another copy can bring it back."""
    unlock = ("--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}")
    (signer,) = set(owner.signing_keys()) - set(owner.command("gpg", "--with-colons", "--list-secret-keys", "reader@example.com").decode().split(":"))
    owner.command("gpg", *unlock, "--quick-add-key", signer, "cv25519", "encr", "never")
    owner.command("pass", "init", signer)
    for command in ("export", "check"):
        assert "it opens pass, so pass cannot be its copy" in owner.run(command, "pass", *FEW[:-1])
    assert not (store / f"goabonga-vps/{SIGNING_KEY}.gpg").exists()


def test_a_store_that_leaves_the_computer_is_refused(owner, store):
    owner.command("git", "config", "--global", "user.name", "someone")
    owner.command("git", "config", "--global", "user.email", "someone@example.com")
    owner.command("pass", "git", "init")
    owner.run("export", "pass", *FEW)
    owner.command("pass", "git", "remote", "add", "origin", "https://example.invalid/store")
    assert "--allow-remote accepts it" in owner.run("export", "pass", *FEW, code=1)
    assert "with the next push" in owner.run("export", "pass", "--allow-remote", *FEW)


def test_pass_must_have_a_store(owner):
    assert "pass has no store" in owner.run("export", "pass", *FEW, code=1)


def test_a_locked_store_changes_nothing(owner, store):
    owner.run("export", "pass", *FEW)
    owner.command("gpgconf", "--kill", "gpg-agent")
    owner.types("another one")
    before = owner.files()
    assert "pass does not open" in owner.run("import", "pass", *FEW, code=1)
    assert owner.files() == before

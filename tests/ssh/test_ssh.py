# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the ssh role on a real server, whose settings are put back at the end."""

import time

import pytest

FILE = "/etc/ssh/sshd_config.d/00-goabonga-vps.conf"
UNIT = "goabonga-vps-ssh-rollback.timer"
WANTED = {"MaxAuthTries": 3, "PermitRootLogin": False, "X11Forwarding": False}
RUNNING = {"maxauthtries": "3", "permitrootlogin": "no", "x11forwarding": "no"}


class Server:
    def __init__(self, host):
        self.host = host

    @property
    def file(self):
        return self.host.file(FILE)

    @property
    def settings(self):
        """What the server uses."""
        lines = self.host.check_output("/usr/sbin/sshd -T").splitlines()
        return dict(line.split(" ", 1) for line in lines if " " in line)

    def reset(self):
        self.host.check_output(f"rm -f {FILE} && systemctl try-reload-or-restart ssh.service")

    def assert_no_rollback_left(self):
        assert self.host.run(f"systemctl is-active {UNIT}").stdout.strip() == "inactive"
        assert not self.host.file("/run/goabonga-vps-ssh").exists


@pytest.fixture(scope="module")
def original(host):
    """The file of the host, put back at the end."""
    file = host.file(FILE)
    content = file.content_string if file.exists else None
    # sshd needs it to check its configuration, and the socket creates it later.
    host.check_output("mkdir -p /run/sshd")
    yield
    if content is None:
        host.check_output(f"rm -f {FILE}")
    else:
        host.check_output(f"printf %%s %s > {FILE}", content)
    host.check_output("systemctl try-reload-or-restart ssh.service")


@pytest.fixture
def server(host, original):
    server = Server(host)
    server.reset()
    return server


@pytest.fixture
def ssh(run_role):
    def run(settings=None, check=False, **options):
        return run_role("ssh", {"ssh_settings": settings or {}, "ssh_rollback_delay": 60}, check=check, **options)

    return run


def reachable(server):
    try:
        return server.host.run("true").succeeded
    except RuntimeError:
        # How testinfra reports a connection that is refused.
        return False


def test_does_nothing_by_default(server, ssh):
    run = ssh()
    assert not run.failed
    assert run.changed == 0
    assert not server.file.exists


def test_check_mode_announces_the_change_and_makes_none(server, ssh):
    before = server.settings
    run = ssh(WANTED, check=True)
    assert not run.failed
    assert run.changed == 1
    assert not server.file.exists
    assert server.settings == before


def test_changes_the_settings_once(server, ssh):
    run = ssh(WANTED)
    assert not run.failed
    assert run.changed == 1
    assert RUNNING.items() <= server.settings.items()
    assert (server.file.user, server.file.group, server.file.mode) == ("root", "root", 0o644)
    server.assert_no_rollback_left()

    run = ssh(WANTED)
    assert not run.failed
    assert run.changed == 0


def test_wins_over_the_files_of_the_image(server, ssh):
    other = "/etc/ssh/sshd_config.d/50-goabonga-vps-test.conf"
    server.host.check_output(f"echo MaxAuthTries 9 > {other}")
    try:
        assert server.settings["maxauthtries"] == "9"
        assert not ssh(WANTED).failed
        assert server.settings["maxauthtries"] == "3"
    finally:
        server.host.check_output(f"rm {other}")


def test_puts_the_previous_settings_back_when_the_server_refuses_one(server, ssh):
    assert not ssh(WANTED).failed
    before = server.file.content_string
    run = ssh({**WANTED, "MaxAuthTries": "many"})
    assert run.failed
    assert run.says("The previous settings were put back")
    assert server.file.content_string == before
    assert RUNNING.items() <= server.settings.items()
    server.assert_no_rollback_left()


def test_ignores_the_copy_left_by_a_previous_rollback(server, ssh):
    server.host.check_output("mkdir -p /run/goabonga-vps-ssh")
    server.host.check_output("echo MaxAuthTries 9 > /run/goabonga-vps-ssh/previous.conf")
    assert ssh({"MaxAuthTries": "many"}).failed
    assert not server.file.exists
    server.assert_no_rollback_left()


def test_reports_a_setting_that_another_file_wins(server, ssh):
    other = "/etc/ssh/sshd_config.d/00-aaa-goabonga-vps-test.conf"
    server.host.check_output(f"echo MaxAuthTries 9 > {other}")
    try:
        run = ssh(WANTED)
        assert run.failed
        assert run.says("The SSH server uses MaxAuthTries 9, wanted 3")
        assert not server.file.exists
        server.assert_no_rollback_left()
    finally:
        server.host.check_output(f"rm {other}")


def test_the_host_recovers_by_itself_when_ansible_is_locked_out(server, ssh, target):
    if target == "runner":
        pytest.skip("the runner is not reached through SSH")
    run = ssh({"AllowUsers": "goabonga-vps-nobody"}, unreachable=True)
    assert run.failed
    assert not reachable(server), "the setting does not lock out"
    deadline = time.monotonic() + 90
    while not reachable(server) and time.monotonic() < deadline:
        time.sleep(3)
    assert reachable(server), "the host did not put the previous settings back"
    assert not server.file.exists
    assert not ssh(WANTED).failed


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"PubkeyAuthentication": False}, "does not manage the SSH setting"),
        ({"Port": 2222}, "does not manage the SSH setting"),
        ({"Max Auth": 3}, "does not manage the SSH setting"),
        ({"Banner": "none\nPermitRootLogin yes"}, "words on a single line"),
    ],
    ids=["keys", "port", "name", "two lines"],
)
def test_refuses_an_invalid_setting_before_any_change(server, ssh, settings, message):
    run = ssh(settings)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)
    assert not server.file.exists

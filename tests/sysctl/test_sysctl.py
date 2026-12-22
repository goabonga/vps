# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the sysctl role on a real kernel, whose values are put back at the end."""

from pathlib import Path

import pytest
import yaml

FILE = "/etc/sysctl.d/99-goabonga-vps-test.conf"
RUNTIME_FILE = "/run/goabonga-vps-sysctl.conf"

# What most tests start from, and ask for.
START = {"vm.dirty_ratio": 21, "vm.swappiness": 61}
WANTED = {"vm.dirty_ratio": 25, "vm.swappiness": 33}
# The kernel refuses this swappiness, after vm.dirty_ratio was changed.
REFUSED = {"vm.dirty_ratio": 27, "vm.swappiness": 100000}

ROLE = Path(__file__).resolve().parents[2] / "roles" / "sysctl"
PROFILES = yaml.safe_load((ROLE / "vars" / "main.yml").read_text())["sysctl_profile_parameters"]
# An inventory may set some variables: every test starts from the defaults.
DEFAULTS = {**yaml.safe_load((ROLE / "defaults" / "main.yml").read_text()), "sysctl_config_file": FILE}


class Kernel:
    """The kernel parameters of the host, and the file that the role manages."""

    def __init__(self, host):
        self.host = host

    def read(self, names):
        lines = self.host.check_output("sysctl -e " + " ".join(names))
        return {name: int(value) for name, value in (line.split(" = ") for line in lines.splitlines())}

    def write(self, values):
        self.host.check_output("sysctl -w " + " ".join(f"{name}={value}" for name, value in values.items()))

    @property
    def file(self):
        return self.host.file(FILE)

    @property
    def settings(self):
        """The parameters of the file, or None without a file."""
        if not self.file.exists:
            return None
        lines = [line for line in self.file.content_string.splitlines() if line and not line.startswith("#")]
        return {name: int(value) for name, value in (line.split(" = ") for line in lines)}

    def remove_files(self):
        self.host.check_output(f"rm -f {FILE} {RUNTIME_FILE}")


@pytest.fixture(scope="module")
def kernel(host):
    kernel = Kernel(host)
    names = sorted({*START, *(name for profile in PROFILES.values() for name in profile)})
    before = kernel.read(names)
    yield kernel
    kernel.remove_files()
    after = kernel.read(names)
    changed = {name: value for name, value in before.items() if after[name] != value}
    if changed:
        kernel.write(changed)


@pytest.fixture
def start(kernel):
    """A host that the role never configured."""
    kernel.remove_files()
    kernel.write(START)


@pytest.fixture(scope="module")
def configured_file(kernel, sysctl):
    """The file that the role writes for WANTED."""
    kernel.remove_files()
    assert not sysctl(WANTED).failed
    return kernel.file.content_string


@pytest.fixture
def configured(kernel, configured_file):
    """A host that the role configured with WANTED."""
    kernel.write(WANTED)
    kernel.host.check_output("printf %%s %s > %s", configured_file, FILE)
    kernel.host.check_output("chmod 0644 %s", FILE)


@pytest.fixture(scope="module")
def sysctl(run_role):
    """Runs the role: sysctl({"vm.swappiness": 33}, apply=False)."""

    def run(parameters=None, check=False, **options):
        variables = {f"sysctl_{name}": value for name, value in options.items()}
        return run_role("sysctl", {**DEFAULTS, "sysctl_parameters": parameters or {}, **variables}, check=check)

    return run


def assert_untouched(kernel):
    assert kernel.settings is None
    assert kernel.read(START) == START


@pytest.mark.parametrize("variables", [{}, {"parameters": WANTED, "enabled": False}], ids=["default", "disabled"])
def test_does_nothing(kernel, start, sysctl, variables):
    run = sysctl(**variables)
    assert not run.failed
    assert run.changed == 0
    assert_untouched(kernel)


def test_check_mode_announces_the_changes_and_makes_none(kernel, start, sysctl):
    run = sysctl(WANTED, check=True)
    assert not run.failed
    assert run.changed == 2
    assert_untouched(kernel)


def test_applies_and_persists(kernel, start, sysctl):
    run = sysctl(WANTED)
    assert not run.failed
    assert run.changed == 2
    assert kernel.read(WANTED) == WANTED
    assert kernel.settings == WANTED
    assert (kernel.file.user, kernel.file.group, kernel.file.mode) == ("root", "root", 0o644)


def test_changes_nothing_the_second_time(kernel, configured, sysctl):
    run = sysctl(WANTED)
    assert not run.failed
    assert run.changed == 0


def test_repairs_a_value_changed_by_hand(kernel, configured, sysctl):
    kernel.write({"vm.swappiness": 61})
    run = sysctl(WANTED)
    assert not run.failed
    assert run.changed == 1
    assert kernel.read(WANTED) == WANTED
    assert kernel.settings == WANTED


def test_puts_everything_back_when_the_kernel_refuses_a_value(kernel, configured, configured_file, sysctl):
    run = sysctl(REFUSED)
    assert run.failed
    assert kernel.read(WANTED) == WANTED
    assert kernel.file.content_string == configured_file
    assert run.says("values put back ['vm.dirty_ratio']")
    assert run.says("configuration file restored")


def test_removes_its_new_file_when_the_kernel_refuses_a_value(kernel, start, sysctl):
    run = sysctl(REFUSED)
    assert run.failed
    assert_untouched(kernel)
    assert run.says("configuration file removed")


def test_applies_without_persisting(kernel, start, sysctl):
    run = sysctl(WANTED, persistent=False)
    assert not run.failed
    assert kernel.read(WANTED) == WANTED
    assert kernel.settings is None


def test_persists_without_applying(kernel, start, sysctl):
    run = sysctl(WANTED, apply=False, verify=False)
    assert not run.failed
    assert kernel.read(START) == START
    assert kernel.settings == WANTED


def test_reports_a_drift_without_repairing_it(kernel, start, sysctl):
    run = sysctl(WANTED, apply=False, persistent=False)
    assert run.failed
    assert_untouched(kernel)
    assert run.says("vm.swappiness: running 61, wanted 33")


def test_applies_every_profile_and_the_explicit_parameters_win(kernel, start, sysctl):
    run = sysctl({"vm.swappiness": 33}, profiles=list(PROFILES))
    assert not run.failed
    expected = {name: value for profile in PROFILES.values() for name, value in profile.items()}
    expected["vm.swappiness"] = 33
    assert kernel.read(expected) == expected


def test_refuses_a_parameter_the_kernel_does_not_have(kernel, start, sysctl):
    run = sysctl({"vm.swappiness": 33, "vm.not_a_parameter": 1})
    assert run.failed
    assert_untouched(kernel)
    assert run.says("not present in the running kernel: vm.not_a_parameter")


def test_skips_that_parameter_when_not_strict(kernel, start, sysctl):
    run = sysctl({"vm.swappiness": 33, "vm.not_a_parameter": 1}, strict=False)
    assert not run.failed
    assert kernel.read(["vm.swappiness"]) == {"vm.swappiness": 33}
    assert kernel.settings == {"vm.swappiness": 33}


@pytest.mark.parametrize(
    ("variables", "message"),
    [
        ({"parameters": {"vm.swappiness": 33, "vm/dirty ratio": 25}}, "Invalid sysctl parameter name"),
        ({"parameters": {"vm.swappiness": True}}, "must be an integer or a string"),
        ({"parameters": {"vm.swappiness": "33\nvm.dirty_ratio = 25"}}, "must be a single line"),
        ({"parameters": WANTED, "config_file": "/etc/sysctl.conf"}, "Invalid sysctl_config_file"),
        ({"profiles": ["unknown"]}, "value of sysctl_profiles must be one"),
    ],
    ids=["name", "boolean", "two lines", "file outside of /etc/sysctl.d", "unknown profile"],
)
def test_refuses_an_invalid_variable_before_any_change(kernel, start, sysctl, variables, message):
    run = sysctl(**variables)
    assert run.failed
    assert run.changed == 0
    assert_untouched(kernel)
    assert run.says(message)

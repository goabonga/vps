#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Gives the cluster the settings of the emails that its alerts send, and tries them.

Nothing that is given is ever printed, nor kept on this computer: it goes to OpenBao.

  set    asks for the mail server, its port, the sender, the recipient, the user and the
         password, and shows none of them while they are typed. Without a terminal, reads them
         as JSON on the standard input: host, port, from, to, username, password. Then restarts
         Alertmanager, which uses them. Call it again to change them: all of them are asked.
  test   has Alertmanager send an email that says that it is a test, then another one that says
         that it is over, and tells whether the mail server took the first one.

Usage: scripts/alert-email.py set|test
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
"""

import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

KUBECTL = shlex.split(os.environ.get("KUBECTL", "kubectl"))
NAMESPACE = "--namespace=monitoring"
SECRET = "externalsecret/alertmanager-email"  # noqa: S105 - its name
POD = "--selector=app.kubernetes.io/name=alertmanager"
ADDRESS = (r"[^\s@<>,;{}]+@[A-Za-z0-9.-]+\.[A-Za-z0-9-]+", "an address such as alerts@example.invalid")
# What is asked, what it looks like, and what to say when it does not.
SETTINGS = {
    "host": ("Mail server", r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", "a name such as smtp.example.invalid"),
    "port": ("Port, 465 or 587", r"465|587", "465 or 587: the network of the cluster opens no other one"),
    "from": ("Sender", *ADDRESS),
    "to": ("Recipient", *ADDRESS),
    "username": ("User", r".+", "not empty"),
    "password": ("Password", r".+", "not empty"),
}
COUNTERS = '{__name__=~"alertmanager_notification_requests_(failed_)?total", integration="email"}[5m]'


def fail(message):
    sys.exit(f"alert-email.py: {message}")


def kubectl(*arguments):
    # Quoted, as ssh gives the command to a shell.
    quoted = map(shlex.quote, arguments) if Path(KUBECTL[0]).name == "ssh" else arguments
    run = subprocess.run([*KUBECTL, NAMESPACE, *quoted], stdout=subprocess.PIPE, text=True, check=False)
    if run.returncode:
        fail(f"kubectl {' '.join(arguments[:2])} failed")
    return run.stdout


def eventually(check, seconds):
    """What the check gives, as soon as it gives something."""
    end = time.monotonic() + seconds
    while not (found := check()) and time.monotonic() < end:
        time.sleep(3)
    return found


def ask():
    if not sys.stdin.isatty():
        try:
            given = json.load(sys.stdin)
            return {name: str(given[name]) for name in SETTINGS}
        except (ValueError, KeyError, TypeError):
            fail(f"the standard input is not JSON with {', '.join(SETTINGS)}")
    print("Nothing is shown while you type.")
    return {name: getpass.getpass(f"{question}: ") for name, (question, _, _) in SETTINGS.items()}


def store():
    settings = ask()
    for name, (question, shape, wanted) in SETTINGS.items():
        # Without the value: it would stay on the screen.
        if not re.fullmatch(shape, settings[name]):
            fail(f"{question}: this must be {wanted}")
    script = Path(__file__).resolve().with_name("openbao.py")
    command = [script, "put", "monitoring/alertmanager", "email"]
    if subprocess.run(command, input=json.dumps(settings), text=True, check=False).returncode:
        fail("the settings are not in OpenBao: nothing changed")
    # External Secrets copies them within 5 minutes: at once when it is asked.
    status = ("get", SECRET, "--output=jsonpath={.status.refreshTime} {.status.conditions[?(@.type=='Ready')].status}")
    before = kubectl(*status).split(" ")[0]
    # Two copies in the same second would look like one.
    time.sleep(1)
    kubectl("annotate", SECRET, f"force-sync={time.time_ns()}", "--overwrite")

    def copied():
        at, _, ready = kubectl(*status).partition(" ")
        return at != before and ready == "True"

    if not eventually(copied, 120):
        fail(f"External Secrets did not copy the settings: kubectl {NAMESPACE} describe {SECRET} says why")
    kubectl("delete", "pod", POD)
    kubectl("rollout", "status", "deployment/alertmanager", "--timeout=120s")
    print("Alertmanager uses the settings. Try them: scripts/alert-email.py test")


def counters():
    """How many emails were tried and refused, and when this was measured."""
    options = ("--format=json", "--http.config.file=/etc/prometheus/probe.yaml", "https://localhost:9090")
    said = kubectl("exec", "prometheus-0", "--", "/bin/promtool", "query", "instant", *options, COUNTERS)
    last = {item["metric"]["__name__"]: item["values"][-1] for item in json.loads(said)}
    if len(last) != 2:
        return None
    failed, tried = (last[name] for name in sorted(last, key=lambda name: "failed" not in name))
    return min(failed[0], tried[0]), int(tried[1]), int(failed[1])


def measured(after, seconds=150):
    """The next measure: Alloy takes one each minute."""

    def newer():
        found = counters()
        return found if found and found[0] > after else None

    return eventually(newer, seconds)


def test():
    # A comparison, that shows nothing.
    same = "test -s /email/alertmanager.yaml && cmp -s /email/alertmanager.yaml /run/alertmanager/alertmanager.yaml && echo on || echo off"
    if kubectl("exec", "deployment/alertmanager", "--", "sh", "-c", same).strip() != "on":
        fail("the emails are off, or their settings are not valid: use scripts/alert-email.py set")
    print("This takes up to 6 minutes.")
    first = counters()
    # From the pod that runs now, and after what was sent before.
    before = measured(first[0] if first else 0)
    if not before:
        fail("Prometheus has no measure of Alertmanager: nothing was sent")
    now = datetime.now(UTC)
    kubectl(
        "exec",
        "deployment/alertmanager",
        "--",
        "amtool",
        "--alertmanager.url=https://localhost:9093",
        "--http.config.file=/config/client.yaml",
        "alert",
        "add",
        "EmailTest",
        "severity=info",
        '--annotation=summary="This is a test, nothing is wrong."',
        f"--start={now:%Y-%m-%dT%H:%M:%SZ}",
        f"--end={now + timedelta(seconds=30):%Y-%m-%dT%H:%M:%SZ}",
    )
    after, end = before, time.monotonic() + 180
    while time.monotonic() < end and (found := measured(after[0])):
        after = found
        if after[1] > before[1]:
            break
    tried, failed = after[1] - before[1], after[2] - before[2]
    if tried > failed:
        print("The mail server took the email. Look for it, also in the spam. The one that says that it is over follows.")
        return
    why = f'kubectl {NAMESPACE} logs deployment/alertmanager | grep -i "notify"'
    fail(f"{'the email was refused' if tried else 'the mail server does not answer'}. This says why, and may show the addresses: {why}")


def main():
    actions = {"set": store, "test": test}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (["-h"], ["--help"]) else 2)
    actions[sys.argv[1]]()


if __name__ == "__main__":
    main()

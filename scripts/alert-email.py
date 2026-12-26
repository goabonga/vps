#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Gives the cluster the settings of the emails that its alerts send, and tries them.

Nothing that is given is ever printed, nor kept on this computer: it goes to OpenBao.

  set    asks for the mail server, its port, the sender, the user, the password and the
         recipient, and shows none of them while they are typed. Without a terminal, reads them
         as JSON on the standard input: host, port, from, username, password, to. Then restarts
         Alertmanager, which uses them. Call it again to change them: all of them are asked.
  test   has Alertmanager send an email that says that it is a test, then another one that says
         that it is over, and tells whether the mail server took the first one.

Usage: scripts/alert-email.py set|test
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
"""

import json
import sys
import time
from datetime import UTC, datetime, timedelta
from functools import partial

import email_settings
from email_settings import eventually, fail

NAMESPACE = "monitoring"
SECRET = "alertmanager-email"  # noqa: S105 - its name
SETTINGS = {**email_settings.SENDING, "to": ("Recipient", *email_settings.ADDRESS)}
COUNTERS = '{__name__=~"alertmanager_notification_requests_(failed_)?total", integration="email"}[5m]'
kubectl = partial(email_settings.kubectl, NAMESPACE)


def store():
    email_settings.give("monitoring/alertmanager", SETTINGS, NAMESPACE, SECRET)
    kubectl("delete", "pod", "--selector=app.kubernetes.io/name=alertmanager")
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
    why = f'kubectl --namespace={NAMESPACE} logs deployment/alertmanager | grep -i "notify"'
    fail(f"{'the email was refused' if tried else 'the mail server does not answer'}. This says why, and may show the addresses: {why}")


def main():
    actions = {"set": store, "test": test}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (["-h"], ["--help"]) else 2)
    actions[sys.argv[1]]()


if __name__ == "__main__":
    main()

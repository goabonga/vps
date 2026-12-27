# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Asks for the settings of a mail server, and gives them to a program of the cluster.

What the scripts that give a mail server share. Nothing that is given is ever
printed, nor kept on this computer: it goes to OpenBao, and External Secrets copies it from there.
"""

import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

KUBECTL = shlex.split(os.environ.get("KUBECTL", "kubectl"))
ADDRESS = (r"[^\s@<>,;{}]+@[A-Za-z0-9.-]+\.[A-Za-z0-9-]+", "an address such as alerts@example.invalid")
# What is asked, what it looks like, and what to say when it does not.
SENDING = {
    "host": ("Mail server", r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", "a name such as smtp.example.invalid"),
    "port": ("Port, 465 or 587", r"465|587", "465 or 587: the network of the cluster opens no other one"),
    "from": ("Sender", *ADDRESS),
    "username": ("User", r".+", "not empty"),
    "password": ("Password", r".+", "not empty"),
}


def fail(message):
    sys.exit(f"{Path(sys.argv[0]).name}: {message}")


def kubectl(namespace, *arguments):
    # Quoted, as ssh gives the command to a shell.
    quoted = map(shlex.quote, arguments) if Path(KUBECTL[0]).name == "ssh" else arguments
    command = [*KUBECTL, f"--namespace={namespace}", *quoted]
    run = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=False)
    if run.returncode:
        fail(f"kubectl {' '.join(arguments[:2])} failed")
    return run.stdout


def eventually(check, seconds):
    """What the check gives, as soon as it gives something."""
    end = time.monotonic() + seconds
    while not (found := check()) and time.monotonic() < end:
        time.sleep(3)
    return found


def ask(settings):
    if not sys.stdin.isatty():
        try:
            given = json.load(sys.stdin)
            return {name: str(given[name]) for name in settings}
        except (ValueError, KeyError, TypeError):
            fail(f"the standard input is not JSON with {', '.join(settings)}")
    print("Nothing is shown while you type.")
    return {name: getpass.getpass(f"{question}: ") for name, (question, _, _) in settings.items()}


def give(application, settings, namespace, secret):
    """Puts them in OpenBao, as the secret "email" of the application, and waits for their copy."""
    given = ask(settings)
    for name, (question, shape, wanted) in settings.items():
        # Without the value: it would stay on the screen.
        if not re.fullmatch(shape, given[name]):
            fail(f"{question}: this must be {wanted}")
    command = [Path(__file__).resolve().with_name("openbao.py"), "put", application, "email"]
    if subprocess.run(command, input=json.dumps(given), text=True, check=False).returncode:
        fail("the settings are not in OpenBao: nothing changed")
    # External Secrets copies them within 5 minutes: at once when it is asked.
    copy = f"externalsecret/{secret}"
    status = ("get", copy, "--output=jsonpath={.status.refreshTime} {.status.conditions[?(@.type=='Ready')].status}")
    before = kubectl(namespace, *status).split(" ")[0]
    # Two copies in the same second would look like one.
    time.sleep(1)
    kubectl(namespace, "annotate", copy, f"force-sync={time.time_ns()}", "--overwrite")

    def copied():
        at, _, ready = kubectl(namespace, *status).partition(" ")
        return at != before and ready == "True"

    if not eventually(copied, 120):
        fail(f"External Secrets did not copy the settings: kubectl --namespace={namespace} describe {copy} says why")

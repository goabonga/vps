#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Gives the accounts the settings of the emails that they send: the links and the warnings.

Nothing that is given is ever printed, nor kept on this computer: it goes to OpenBao. Until then
the accounts run without emails: an invitation is a link that a command prints.

  set    asks for the mail server, its port, the sender, the user and the password, and shows
         none of them while they are typed. Without a terminal, reads them as JSON on the
         standard input: host, port, from, username, password. Then restarts the accounts, which
         do not answer for less than a minute. Call it again to change them: all are asked.

Usage: scripts/accounts-email.py set
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
"""

import sys

import email_settings

NAMESPACE = "auth"


def store():
    email_settings.give("auth/auth", email_settings.SENDING, NAMESPACE, "auth-email")
    # They read the settings when they start.
    email_settings.kubectl(NAMESPACE, "delete", "pod", "--selector=app.kubernetes.io/name=vps-auth")
    email_settings.kubectl(NAMESPACE, "rollout", "status", "deployment/auth", "--timeout=180s")
    print("The accounts use the settings. Try them: ask for a new password on the page of the sign-in.")


def main():
    if sys.argv[1:] != ["set"]:
        print(__doc__)
        sys.exit(0 if sys.argv[1:] in (["-h"], ["--help"]) else 2)
    store()


if __name__ == "__main__":
    main()

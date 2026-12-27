#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
#
# Imports GPG_PRIVATE_KEY, unlocks it with GPG_PASSPHRASE, and sets the git repository of the
# current directory to sign with it.
set -euo pipefail

for name in GPG_PRIVATE_KEY GPG_PASSPHRASE; do
  if [ -z "${!name:-}" ]; then
    echo "::error::the ${name} secret is required"
    exit 1
  fi
done

# The agent keeps the passphrase for git, and would forget it after 10 minutes: a deployment may take
# longer before it commits. This is more than the time that any job has.
home=$(gpgconf --list-dirs homedir)
(umask 077 && mkdir -p "$home")
printf '%s\n' "default-cache-ttl 7200" "max-cache-ttl 7200" >> "${home}/gpg-agent.conf"
gpgconf --reload gpg-agent

gpg --batch --quiet --import <<< "$GPG_PRIVATE_KEY"
gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 3 --sign \
  3<<< "$GPG_PASSPHRASE" <<< test > /dev/null

keys=$(gpg --list-secret-keys --with-colons)
git config user.signingkey "$(awk -F: '$1 == "sec" && !seen++ {print $5}' <<< "$keys")"
# GitHub only marks a signature "Verified" when the committer is an identity of the key.
identity=$(awk -F: '$1 == "uid" && !seen++ {print $10}' <<< "$keys")
git config user.name "${identity% <*}"
identity=${identity##*<}
git config user.email "${identity%>}"

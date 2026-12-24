#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
#
# Makes the head of a deployment pull request: a branch with one commit on top of what is
# deployed, which holds the files of the commit to deploy.
#
# GitHub does not rebase a pull request of more than 100 commits, and main moves on by more
# between two deployments. One commit is enough: the merge is only the go signal, the apply
# then takes the signed commits of main. This one is signed as well, since the branches of
# the deployments refuse the others.
#
# Usage: scripts/plan-branch.sh <deployed branch> <branch> <commit> <message>
#   GH_TOKEN         a token that may push to the repository, for gh
#   GPG_PRIVATE_KEY  the key that signs, and GPG_PASSPHRASE. Without them, the key that git
#                    is set to use, if any.
set -euo pipefail

base=$1 branch=$2 commit=$3 message=$4

sign=()
if [ -n "${GPG_PRIVATE_KEY:-}" ]; then
  GNUPGHOME=$(mktemp -d)
  export GNUPGHOME
  trap 'gpgconf --kill gpg-agent; rm -rf "$GNUPGHOME"' EXIT
  gpg --batch --quiet --import <<< "$GPG_PRIVATE_KEY"
  # The agent then keeps the passphrase for git.
  gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --sign \
    3<<< "${GPG_PASSPHRASE:-}" <<< test > /dev/null
  keys=$(gpg --list-secret-keys --with-colons)
  sign=("-S$(awk -F: '$1 == "sec" && !seen++ {print $5}' <<< "$keys")")
  # GitHub only trusts the signature of a committer that the key names.
  identity=$(awk -F: '$1 == "uid" && !seen++ {print $10}' <<< "$keys")
  export GIT_AUTHOR_NAME="${identity% <*}" GIT_COMMITTER_NAME="${identity% <*}"
  identity=${identity##*<}
  export GIT_AUTHOR_EMAIL="${identity%>}" GIT_COMMITTER_EMAIL="${identity%>}"
elif git config user.signingkey > /dev/null; then
  sign=(-S)
fi

git fetch --quiet origin "refs/heads/${base}"
head=$(git commit-tree "${commit}^{tree}" -p FETCH_HEAD "${sign[@]}" -m "$message")
git -c credential.helper= -c credential.helper='!gh auth git-credential' \
  push --quiet --force origin "${head}:refs/heads/${branch}"
echo "${branch} is at ${head}, on top of ${base}."

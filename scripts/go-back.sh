#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Opens the pull request that puts a component of the cluster back as an earlier release of
# kubernetes/ had it. Its settings in kubernetes/environments/ stay: it says so when they changed.
# The commit is signed by the key that git is set to use.
#
# vps-bdd and vps-auth-tables, the tables of the accounts, do not get earlier files: the last image is
# the one that undoes the migrations, see scripts/database-back.py.
#
# Usage: scripts/go-back.sh <component> <release>, from an up-to-date main with its tags
#   DRY_RUN      "true" only shows the files that would change
#   ENVIRONMENT  for the tables, where the services run
#   LOSE_DATA    for the tables, "true" accepts the loss of the data that it lists
#   GH_TOKEN     a token that may push and open pull requests
set -euo pipefail

component=$1 release=$2
branch="go-back/${component}"
# The database whose tables go back.
case "$component" in
  vps-bdd) database="bdd" ;;
  vps-auth-tables) database="auth" ;;
  *) database="" ;;
esac
path="kubernetes/components/${database:+vps-}${database:-$component}"

fail() { echo "go-back.sh: $1"; exit 1; }

git rev-parse --quiet --verify "refs/tags/${release}^{commit}" > /dev/null || fail "there is no such release"
git merge-base --is-ancestor "refs/tags/${release}" HEAD || fail "this release is not in main"
[ -n "$(git ls-tree "refs/tags/${release}" "${path}/")" ] || fail "this release has no such component"
git diff --quiet HEAD || fail "the working tree has changes"

# Nothing is pushed yet: a clone of a pipeline goes away, whatever this changed.
if [ "$database" ]; then
  python3 scripts/database-back.py "$database" "$ENVIRONMENT" "$release"
elif git diff --quiet "refs/tags/${release}" HEAD -- "$path"; then
  fail "the component did not change since this release: another one is the cause"
elif [ "$component" = "vps-auth" ] &&
  ! git show "refs/tags/${release}:${path}/release.yaml" | grep -q "newer than this image"; then
  fail "the accounts of this release do not start on newer tables: choose a later one"
else
  echo "What going back changes:"
  git diff --stat HEAD "refs/tags/${release}" -- "$path"
  if ! git diff --quiet "refs/tags/${release}" HEAD -- "kubernetes/environments/*/${component}.yaml"; then
    echo "Its settings in kubernetes/environments/ changed too. They stay as they are: read them."
  fi
fi
if [ "${DRY_RUN:-true}" != "false" ]; then echo "Nothing was opened: this is a dry run."; exit 0; fi

if [ -n "$(git ls-remote origin "refs/heads/${branch}")" ]; then
  fail "the branch ${branch} exists already: finish or delete it first"
fi
git switch --quiet --create "$branch"
if [ "$database" ]; then
  git add -- "$path"
else
  # Removed first, so that a file that came after the release goes away.
  git rm -r --quiet -- "$path"
  git checkout --quiet "refs/tags/${release}" -- "$path"
fi
# Not the message of git: multicz makes a release of this one.
subject="revert(kubernetes): go back to the ${component} of ${release}"
git commit --quiet -S --message "$subject"
git push --quiet origin "HEAD:refs/heads/${branch}"
gh pr create --base main --head "$branch" --title "$subject" --body \
  "Puts \`${path}\` back as \`${release}\` had it. Nothing is deployed before the merge, then the approval of the deployment that follows: see \`docs/runbooks/go-back.md\`."

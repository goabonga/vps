#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Runs the site playbook of the installed collection in check mode, and writes
# what it would change to a file that two runs can compare (see
# scripts/callbacks/changes.py). The plan and the apply both use it, so that
# their checks are made the same way.
#
# The output holds diffs of the host: keep it out of the public logs.
#
# Usage: scripts/ansible-check.sh <env> <deployment version> <changes file>

set -euo pipefail

env=${1:?environment}
version=${2:?deployment version}
changes=${3:?changes file}

rm -f "$changes"
# INJECT_INVOCATION gives the callback the arguments of the modules, for those
# that have no diff.
CHANGES_FILE="$changes" \
  ANSIBLE_INJECT_INVOCATION=true \
  ANSIBLE_CALLBACK_PLUGINS=scripts/callbacks \
  ANSIBLE_CALLBACKS_ENABLED=changes \
  uv run --no-sync ansible-playbook -i "inventories/${env}" goabonga.vps.site \
  --check --diff -e "deployment_version=${version}"

# Ansible only warns about a callback that it cannot load.
if [ ! -s "$changes" ]; then
  echo "ansible-check.sh: the changes were not written" >&2
  exit 1
fi

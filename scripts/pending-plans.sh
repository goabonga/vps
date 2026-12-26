#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
#
# Prints the plan workflows that have something to look at, one per line: ansible-plan,
# kubernetes-plan, terragrunt-plan.
#
# A component ansible-<env>, kubernetes-<env> or terragrunt-<env> is what an environment runs,
# and the branch of the same name, with a slash, is what was last deployed there. Its workflow
# plans when `multicz changed` names it since that branch: something it ships changed, as its
# depends_on says. It keeps planning after each push until the deployment is done, so its pull
# request always shows the last state of main.
#
# Usage: scripts/pending-plans.sh
#   In a clone with the whole history, on the commit to plan.
set -euo pipefail

components=$(multicz config --output json \
  | jq -r '.components | keys[] | select(test("^(ansible|kubernetes|terragrunt)-"))')

for component in $components; do
  workflow="${component%%-*}-plan"
  deployed="origin/${component/-//}"
  # Without the branch, the plan tells how to create it.
  if ! git rev-parse --quiet --verify "$deployed" > /dev/null; then
    echo "$workflow"
    continue
  fi
  changed=$(multicz changed --since "$deployed" --output json)
  if jq -e --arg component "$component" '.changed | index($component)' <<< "$changed" > /dev/null; then
    echo "$workflow"
  fi
done | sort -u

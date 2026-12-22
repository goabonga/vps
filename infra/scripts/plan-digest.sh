#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Prints what a plan would change, as JSON that two runs can compare: for each
# unit with changes, the address and the actions of each one, and the SHA-256
# of their content. The JSON plans hold the sensitive values in clear: only that
# hash leaves them.
#
# DIR is the --json-out-dir of `terragrunt run --all -- plan`.
#
# Usage: scripts/plan-digest.sh DIR

set -euo pipefail

dir=${1:?usage: plan-digest.sh DIR}

files=$(cd "$dir" && find . -name tfplan.json | LC_ALL=C sort)
if [ -z "$files" ]; then
  echo "plan-digest.sh: no JSON plan in $dir" >&2
  exit 1
fi

while IFS= read -r file; do
  unit=$(dirname "${file#./}")
  # An import and a move are changes too, even when nothing is updated.
  changes=$(jq -cS '
    if .errored then error("the plan is incomplete") else . end
    | {
        resources: [
          .resource_changes[]?
          | select(.change.actions != ["no-op"] or .change.importing != null or .previous_address != null)
          | {address, previous_address, change}
        ],
        outputs: ((.output_changes // {}) | with_entries(select(.value.actions != ["no-op"])))
      }' "$dir/$file")
  hash=$(sha256sum <<< "$changes" | cut -d' ' -f1)
  jq -c --arg unit "$unit" --arg hash "$hash" '
    [(.resources[] | {address, actions: .change.actions}),
     (.outputs | to_entries[] | {address: "output.\(.key)", actions: .value.actions})]
    | select(length > 0)
    | {unit: $unit, sha256: $hash, changes: .}' <<< "$changes"
done <<< "$files" | jq -sS .

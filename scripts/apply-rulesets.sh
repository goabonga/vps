#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Creates or updates (by name) the repository rulesets defined in
# .github/rulesets/*.json, and the policies of GitHub Actions defined in
# .github/policies/*.json: who and what may start a workflow. Idempotent.
# Needs a plan that supports rulesets on private repositories, or a public
# repository.
#
# Usage: scripts/apply-rulesets.sh [owner/repo]

set -euo pipefail

repo=${1:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}
github="$(dirname "$0")/../.github"

# apply <kind> <path of the API> <filter that lists the existing ones> <file>...
apply() {
  local kind=$1 path="repos/${repo}/$2" list=$3 file name id
  shift 3
  for file in "$@"; do
    name=$(jq -r .name "$file")
    id=$(gh api "$path" --jq "${list} | select(.name == \"${name}\") | .id")
    if [ -n "$id" ]; then
      gh api -X PUT "${path}/${id}" --input "$file" --silent
      echo "updated ${kind} ${name} (${id})"
    else
      gh api -X POST "$path" --input "$file" --silent
      echo "created ${kind} ${name}"
    fi
  done
}

apply ruleset rulesets '.[]' "$github"/rulesets/*.json
apply policy actions/policies '.policies[]' "$github"/policies/*.json

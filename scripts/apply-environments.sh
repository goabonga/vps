#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Creates or updates (by name) the GitHub environments defined in
# .github/environments/*.json: the branches allowed to use them and the users
# who must approve their jobs. Idempotent: an environment that already matches is
# left alone, and one without a file is never touched. The secrets are not
# managed here. Required reviewers need a public repository, or a plan that
# supports them on private ones.
#
# Usage: scripts/apply-environments.sh [--check] [owner/repo]
#   --check  only show the differences; exits with 1 when there are some

set -euo pipefail
# A failed API call must stop the script, never pass for a missing environment.
shopt -s inherit_errexit

check=0
if [ "${1:-}" = "--check" ]; then check=1; shift; fi
repo=${1:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}
dir="$(dirname "$0")/../.github/environments"

# The settings of an environment on GitHub, in the format of the files.
current_settings() {
  local env policies
  env=$(gh api "repos/${repo}/environments/$1")
  policies='{"branch_policies": []}'
  if [ "$(jq '.deployment_branch_policy.custom_branch_policies // false' <<< "$env")" = "true" ]; then
    policies=$(gh api "repos/${repo}/environments/$1/deployment-branch-policies?per_page=100")
  fi
  jq -S --argjson policies "$policies" '
    ([.protection_rules[]? | select(.type == "required_reviewers")][0] // {}) as $rule
    | {
        name,
        branches: ([$policies.branch_policies[].name] | sort),
        reviewers: ([$rule.reviewers[]?.reviewer | .login // .slug] | sort),
        prevent_self_review: ($rule.prevent_self_review // false)
      }' <<< "$env"
}

# apply_settings NAME WANTED: writes the settings, then the allowed branches.
apply_settings() {
  local name=$1 wanted=$2 reviewers='[]' login id policies branch
  while IFS= read -r login; do
    id=$(gh api "users/${login}" --jq .id)
    reviewers=$(jq --argjson id "$id" '. + [{type: "User", id: $id}]' <<< "$reviewers")
  done < <(jq -r '.reviewers[]' <<< "$wanted")

  jq --argjson reviewers "$reviewers" '{
      reviewers: $reviewers,
      prevent_self_review,
      deployment_branch_policy: {protected_branches: false, custom_branch_policies: true}
    }' <<< "$wanted" \
    | gh api -X PUT "repos/${repo}/environments/${name}" --input - --silent

  policies=$(gh api "repos/${repo}/environments/${name}/deployment-branch-policies?per_page=100")
  while IFS= read -r branch; do
    gh api -X POST "repos/${repo}/environments/${name}/deployment-branch-policies" \
      -f name="$branch" -f type=branch --silent
  done < <(jq -r --argjson policies "$policies" '.branches - [$policies.branch_policies[].name] | .[]' <<< "$wanted")
  while IFS= read -r id; do
    gh api -X DELETE "repos/${repo}/environments/${name}/deployment-branch-policies/${id}" --silent
  done < <(jq -r --argjson wanted "$wanted" \
    '.branch_policies[] | select(.name as $n | $wanted.branches | index($n) | not) | .id' <<< "$policies")
}

existing=$(gh api --paginate "repos/${repo}/environments?per_page=100" --jq '.environments[].name')
differences=0
for file in "$dir"/*.json; do
  wanted=$(jq -S '.branches |= sort | .reviewers |= sort' "$file")
  name=$(jq -r .name <<< "$wanted")
  current=""
  if grep -qxF -- "$name" <<< "$existing"; then current=$(current_settings "$name"); fi
  if [ "$current" = "$wanted" ]; then
    echo "environment ${name} is up to date"
    continue
  fi
  differences=1
  if [ -z "$current" ]; then echo "environment ${name} does not exist"; else echo "environment ${name} differs"; fi
  diff -u --label github --label "$(basename "$file")" <(echo "$current") <(echo "$wanted") || true
  if [ "$check" -eq 0 ]; then
    apply_settings "$name" "$wanted"
    echo "applied environment ${name}"
  fi
done

if [ "$check" -eq 1 ] && [ "$differences" -eq 1 ]; then exit 1; fi

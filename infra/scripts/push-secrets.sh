#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
#
# Copies the credentials that the bootstrap created for the pipelines
# (bootstrap.ci_access in configs/<env>/config.yaml) into the secrets of the
# GitHub environments of the same name, in the repository that the access names
# or else in owner/repo (default: this one). The values are read from the remote
# state and sent to gh on its standard input: they are never displayed.
#
# Needs gh, jq and the AWS_* variables of .env (the credential of the bootstrap,
# which must not be used by the pipelines). ENV selects the configuration
# (default: production). The GitHub environments must exist already
# (scripts/apply-environments.sh at the root of the repository, for this one).
#
# Usage: scripts/push-secrets.sh [--check] [owner/repo]
#   --check  only list the secrets that would be written

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

check=0
if [ "${1:-}" = "--check" ]; then check=1; shift; fi
case "${1:-}" in
  -*) echo "push-secrets.sh: unknown option: $1" >&2; exit 2 ;;
esac

if [ -f "$root/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$root/.env"
  set +a
fi
if [ -z "${AWS_ACCESS_KEY_ID:-}" ] || [ -z "${AWS_SECRET_ACCESS_KEY:-}" ]; then
  echo "push-secrets.sh: AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY are required" >&2
  exit 1
fi

repo=${1:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}
outputs=$(cd "$root/bootstrap" && BOOTSTRAP_BACKEND=s3 terragrunt output -json \
  | jq '{credentials: .ci_credentials.value, repositories: (.ci_repositories.value // {})}')
credentials=$(jq .credentials <<< "$outputs")

# Checked before the first write, so that an incomplete output changes nothing.
if ! jq -e 'length > 0 and all(.[][]; type == "string" and length > 0)' <<< "$credentials" > /dev/null; then
  echo "push-secrets.sh: no credential, or an empty one, in the ci_credentials output" >&2
  exit 1
fi
names=$(jq -r --arg repo "$repo" '.repositories as $repositories | .credentials | to_entries[]
  | .key as $env | .value | keys[] | "\($repositories[$env] // $repo) \($env) \(.)"' <<< "$outputs")
while read -r repository environment _; do
  if ! gh api "repos/${repository}/environments/${environment}" --silent; then
    echo "push-secrets.sh: cannot read the GitHub environment ${environment} of ${repository}" >&2
    exit 1
  fi
done <<< "$names"

while read -r repository environment secret; do
  if [ "$check" -eq 1 ]; then
    echo "would write ${secret} in ${environment} of ${repository}"
    continue
  fi
  jq -j --arg e "$environment" --arg s "$secret" '.[$e][$s]' <<< "$credentials" \
    | gh secret set "$secret" --env "$environment" --repo "$repository"
  echo "wrote ${secret} in ${environment} of ${repository}"
done <<< "$names"

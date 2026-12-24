#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
#
# The tracking issue and the pull request of a pending deployment. <deployment> is the branch
# that says what is deployed: ansible/<env>, kubernetes/<env> or terragrunt/<env>.
#
# Usage: scripts/deployment-request.sh open <deployment> <commit> <title> <summary> <details>
#          Opens or updates both. The files <summary> and <details> are in markdown: the issue
#          holds the first one, the pull request holds both, after the number of the issue.
#        scripts/deployment-request.sh close <deployment> <comment> [--merged]
#          Closes both: nothing is pending anymore. With --merged, an issue without an open pull
#          request stays: it is about a merged deployment, whose apply closes it.
#        scripts/deployment-request.sh deployed <deployment> <comment>
#          Closes the issue.
#   GH_TOKEN                          a token that may write the contents, the issues and the
#                                     pull requests
#   GPG_PRIVATE_KEY, GPG_PASSPHRASE   for open: see scripts/plan-branch.sh
#   ASSIGNEE                          for open: who both are assigned to, the owner of the
#                                     token by default
#   REVIEWER                          for open: who must review, the assignee by default
set -euo pipefail

action=$1 base=$2
kind=${base%%/*} env=${base#*/}
head="plan/${kind}-${env}"
issue_title="${kind}(${env}): pending deployment"

find_issue() {
  gh issue list --state open --limit 200 --json number,title \
    | jq -r --arg title "$issue_title" '[.[] | select(.title == $title) | .number][0] // empty'
}

find_pull_request() {
  gh pr list --base "$base" --head "$head" --state open --json number | jq -r '.[0].number // empty'
}

open() {
  local commit=$1 title=$2 summary=$3 details=$4 issue pull_request body
  local assignee=${ASSIGNEE:-@me}
  local reviewer=${REVIEWER:-$assignee}
  if [ "$reviewer" = "@me" ]; then reviewer=$(gh api user --jq .login); fi

  if ! git ls-remote --exit-code origin "refs/heads/${base}" > /dev/null; then
    echo "::error::branch ${base} does not exist on origin - create it once (see docs/reference/github.md)"
    exit 1
  fi
  "$(dirname "$0")/plan-branch.sh" "$base" "$head" "$commit" "$title"

  # The issue comes first: the pull request refers to it. The apply closes it, since a pull
  # request into a branch that is not the default one cannot.
  issue=$(find_issue)
  if [ -z "$issue" ]; then
    issue=$(gh issue create --title "$issue_title" --body-file "$summary" --assignee "$assignee")
    issue=${issue##*/}
  else
    gh issue edit "$issue" --body-file "$summary" --add-assignee "$assignee"
  fi

  body=$(mktemp)
  {
    echo "Tracking issue: #${issue}"
    echo
    cat "$summary" "$details"
  } > "$body"
  pull_request=$(find_pull_request)
  if [ -z "$pull_request" ]; then
    pull_request=$(gh pr create --base "$base" --head "$head" --title "$title" \
      --assignee "$assignee" --body-file "$body")
    pull_request=${pull_request##*/}
  else
    gh pr edit "$pull_request" --title "$title" --body-file "$body" --add-assignee "$assignee"
  fi
  # GitHub refuses to ask the author of the pull request for a review: not an error.
  if ! gh pr edit "$pull_request" --add-reviewer "$reviewer"; then
    echo "::warning::could not request a review from ${reviewer} (is it the author of the pull request?)"
  fi
}

close() {
  local comment=$1 merged=${2:-} issue pull_request
  pull_request=$(find_pull_request)
  if [ -n "$pull_request" ]; then
    gh pr comment "$pull_request" --body "$comment"
    gh pr close "$pull_request"
  elif [ "$merged" = "--merged" ]; then
    exit 0
  fi
  close_issue "$comment"
}

close_issue() {
  local issue
  issue=$(find_issue)
  if [ -n "$issue" ]; then gh issue close "$issue" --comment "$1"; fi
}

shift 2
case "$action" in
  open) open "$@" ;;
  close) close "$@" ;;
  deployed) close_issue "$@" ;;
  *) echo "unknown action: ${action}" >&2; exit 2 ;;
esac

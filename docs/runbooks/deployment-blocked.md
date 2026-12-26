# A deployment is blocked

**First, from your computer: which step stopped?**

```sh
gh run list --limit 10
gh run list --status waiting                 # an apply that waits for an approval holds the others
for layer in terragrunt ansible kubernetes; do gh pr list --base "$layer/production"; done
```

| | |
| --- | --- |
| Identifier | `RB-deployment-blocked` |
| Use it when | a change merged into `main` is not in production |
| Who, access | the owner, with `gh` and the right to approve on GitHub |
| Pipeline | by hand: the pipelines are what is blocked. [`diagnose`](../operations/run-a-runbook.md) still works |
| Impact | none for the visitors: production stays as it was, or half-way after a failed apply |
| Duration | 5 minutes to know why, estimated |
| Last verified | deduced from the workflows. The cases of failures.md that are not verified say so |

## Check first

GitHub itself may have a problem: [githubstatus.com](https://www.githubstatus.com).

## Steps

Follow the path of a change, and stop at the first step that is not done.

| Where it stopped | What to do |
| --- | --- |
| the run `main` failed | `gh run view <id> --log-failed`. A download that failed: `gh run rerun <id> --failed`. Otherwise repair with a commit |
| `main` is a success, but there is no pull request | [No deployment appears](../operations/failures.md#no-deployment-appears). The most frequent: the type of the commit makes no release |
| the plan failed | read it, then start it again: `gh workflow run kubernetes-plan` (or `ansible-plan`, `terragrunt-plan`) |
| the pull request is open | read it and merge it: [Merge and approve](../operations/deploy.md#merge-and-approve) |
| the apply waits | *Review deployments* on the page of the run. **Approve it or reject it**: it holds the queue of the others |
| the apply says that nothing was applied | [the list of its messages](../operations/failures.md#nothing-was-applied-and-a-new-pull-request-opens) |
| Flux did not finish in 15 minutes | [Flux is not ready](alert-flux-not-ready.md). Once every line is ready, `gh run rerun <id> --failed` records the deployment |
| Ansible failed in the middle | [what is applied](../operations/failures.md#ansible-failed-in-the-middle), then repair, and start `ansible-plan` again |
| the push to `main` was refused at the end | [applied, but not recorded](../operations/failures.md#a-push-to-main-was-refused-at-the-end-of-an-apply) |
| `GH_PAT` is refused | [Rotate the GitHub token](rotate-github-token.md) |

## It worked when

The run of the apply is a success, and a new release `kubernetes-production-v...` (or `ansible-`, `terragrunt-`)
exists: `gh release list --limit 5`.

## Go back

Close the pull request to deploy nothing. The next plan opens it again if the change is still on `main`. To undo what
was deployed: [Go back to an earlier version](go-back.md).

## If it fails

Do not push to the branches of the deployments by hand: Flux refuses what the key of the pipelines did not sign,
and the next plan would compare with a wrong state. Leave production as it is, and repair the pipeline.

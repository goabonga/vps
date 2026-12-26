# Go back to an earlier version

**First: is it really the last deployment? `gh release list --limit 10` shows what was deployed, and when.**

| | |
| --- | --- |
| Identifier | `RB-go-back` |
| Use it when | the application or the cluster works worse since a deployment |
| Who, access | the owner, with the repository, a key that signs commits, and the right to approve |
| Pipeline | [`go-back`](../operations/run-a-runbook.md) opens the pull request, with an approval. The rest is the usual path |
| Impact | the fault lasts until the end. The service that goes back restarts |
| Duration | **about 30 minutes**: 7 for the checks of the pull request, then 23 from its merge to the end |
| Last verified | the duration was measured on a correction, [#98](https://github.com/goabonga/vps/pull/98) then [#101](https://github.com/goabonga/vps/pull/101), on 24 December 2026. A return was never done in production |

It takes longer than the 10 minutes that are accepted: the [PCA](../continuity/business-continuity.md#what-is-accepted)
says so. No faster way exists today.

## Check first

- **Flux may have gone back already.** An upgrade of Cilium, of the api, the page or the worker that does not start
  returns to the previous version by itself. This page is for a version that starts, and is wrong.
- **The tables changed in the same deployment?** The previous api must still work with the new tables. The release
  of `vps-bdd` stays: see [Only go forward](../operations/migrations.md#only-go-forward).
- A new major version of PostgreSQL, or another change in the format of data, cannot go back this way.

## Steps

For the api, the page, the worker, Alloy and Grafana, a pipeline does the steps 1 to 3 up to the pull request. It puts the
files of the component back as an earlier release had them, with `scripts/go-back.sh`. Look at the dry run first:

```sh
gh workflow run runbook -f runbook=go-back -f environment=production \
  -f component=vps-api -f release=<kubernetes-v...>
gh workflow run runbook -f runbook=go-back -f environment=production \
  -f component=vps-api -f release=<kubernetes-v...> -f dry_run=false
```

Then go on from the checks of step 3. By hand, or for anything else:

1. Find the commit to undo. For the api, and it is the same for `vps-ssr`, `vps-run` or another component:

    ```sh
    git switch main && git pull
    git log --oneline -5 -- kubernetes/components/vps-api
    ```

2. Undo it on a branch, **with your own message**:

    ```sh
    git switch -c kubernetes-go-back
    git revert --no-commit <commit>
    git diff --staged                        # only what you want to undo
    git commit -S -m "revert(kubernetes): go back to the previous api"
    ```

    > Do not keep the message that Git proposes, `Revert "..."`: it is not a Conventional Commit, multicz makes no
    > release of it, and nothing is deployed. Checked with `multicz plan` on 24 December 2026.

3. Push, open the pull request, wait for its checks, and merge:

    ```sh
    git push -u origin kubernetes-go-back
    gh pr create --base main --fill
    gh pr checks --watch
    ```

4. Follow the run `main` (18 minutes that day), then [merge and approve](../operations/deploy.md#merge-and-approve)
   the deployment that it opens.

**Ansible** goes back in the same way, with `inventories/production/` or `roles/<role>/` and its scope. A role that is
turned off undoes nothing: put the previous value back. **Terragrunt** too, but read its plan twice: a change of
`image_id` reinstalls the server. See [Go back](../operations/deploy.md#go-back).

## It worked when

The apply is a success, and the answer is the wanted version: `curl -sS https://api.goabonga.com/api/version`.

## Go back

Undo the commit of the return in the same way, once the cause is repaired.

## If it fails

The deployment does not finish: [A deployment is blocked](deployment-blocked.md). The previous version fails too: the
cause is not the deployment, go to [The site or the api does not answer](site-or-api-down.md).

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

**When it is urgent, start with the previous services, and leave the database alone.** Their previous version works with
the new tables, and nothing is lost. Even this takes about 30 minutes. The [tables](#the-tables) come after, only if they
are the cause: that makes two deployments, about an hour in all, estimated.

## Check first

- **Flux may have gone back already.** An upgrade of Cilium, of the api, the page or the worker that does not start
  returns to the previous version by itself. This page is for a version that starts, and is wrong.
- **The tables changed in the same deployment?** The previous api still works with the new tables: go back with the
  services only. When the tables themselves are wrong, go on with [The tables](#the-tables).
- A new major version of PostgreSQL, or another change in the format of data, cannot go back this way.

## Steps

For the api, the page, the worker, the accounts, Alloy and Grafana, a pipeline does the steps 1 to 3 up to the pull request. It puts the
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

The accounts (`vps-auth`) only go back to a release whose image starts on newer tables: the pipeline refuses the others.

### The tables

Only when the tables are the cause: [The ways back](../operations/migrations.md#the-ways-back) compares it with the
others. **What was written in what the migrations added is lost.**

1. Go back with `vps-api` and `vps-run` first, with the steps above, up to the end of their deployment. The pipeline
   refuses the tables before.
2. Look at the dry run. It lists the migrations that it undoes, the data that are lost, and what comes back empty. It
   refuses a migration that cannot be undone: only a copy helps then.

    ```sh
    gh workflow run runbook -f runbook=go-back -f environment=production \
      -f component=vps-bdd -f release=<kubernetes-v...>
    ```

3. Open the pull request. `lose_data` says that you accept the loss; leave it out when nothing is lost:

    ```sh
    gh workflow run runbook -f runbook=go-back -f environment=production \
      -f component=vps-bdd -f release=<kubernetes-v...> -f lose_data=true -f dry_run=false
    ```

4. Merge it, then merge and approve its deployment. It [copies the database](../operations/migrations.md#the-copy-that-comes-first)
   first: note the name of the copy, it holds what is lost.

`kubectl -n vps logs job/vps-bdd` then shows `Running downgrade`. Nothing migrates forward before a new version of the
chart, whose migrations are repaired.

**The tables of the accounts** go back with the same steps, with these differences:

- In step 1, the service is `vps-auth`. In steps 2 and 3, the component is `vps-auth-tables`, with the same release.
- Their pod undoes the migrations before it starts: the accounts do not answer meanwhile, and
  `kubectl -n auth logs deployment/auth -c tables-back` shows `Running downgrade`.
- **Before the next version of the accounts, remove the lines that `scripts/database-back.py` wrote** in
  `kubernetes/components/vps-auth/release.yaml`, in the same commit. Left there, they would undo the new migrations at each
  start. So they refuse another image: the release of `vps-auth` fails, in the cluster of the ci first.

## It worked when

The apply is a success, and the answer is the wanted version: `curl -sS https://api.goabonga.com/api/version`.

## Go back

Undo the commit of the return in the same way, once the cause is repaired.

## If it fails

The deployment does not finish: [A deployment is blocked](deployment-blocked.md). The previous version fails too: the
cause is not the deployment, go to [The site or the api does not answer](site-or-api-down.md).

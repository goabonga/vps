# When a deployment fails

First open the summary of the failed run: it says what was, or was not, applied. Then look for the case
here. [A deployment is blocked](../runbooks/deployment-blocked.md) finds which step stopped.

## Nothing was applied, and a new pull request opens

| Message | Cause | What to do |
| --- | --- | --- |
| "is not the reviewed one" | the server or `main` changed after the plan that you read | read and merge the new pull request |
| "are not stored anymore: the plans expire" | the pull request was merged more than 7 days after its plan | same |
| "does not hold what was merged" | another release of `kubernetes/` came before the approval | same |

## Nothing was applied, and the merge is kept

| Message | What to do |
| --- | --- |
| "cannot read the changes of the reviewed check" | the storage did not answer or refused. Run the failed job again. If it persists, check the `AWS_*` secrets of the environment |
| the secret `VPS_KNOWN_HOSTS`, `GH_PAT`, `GPG_PRIVATE_KEY` or `GPG_PASSPHRASE` "is required" | add it, see [GitHub](../reference/github.md#secrets) |
| the host key of the server is refused | the server was reinstalled, or somebody is in the middle. Compare the fingerprint before you change `VPS_KNOWN_HOSTS` |

## Flux did not finish

The branch has moved, but the deployment is not recorded. See what is not ready:

```sh
kubectl -n flux-system get kustomizations,helmreleases
kubectl -n flux-system describe kustomization <name>
kubectl -n <namespace> get pods
kubectl -n <namespace> logs <pod> --all-containers
```

- After a passing problem (a registry that did not answer, a slow start), run the failed job again.
- Otherwise fix `kubernetes/` on `main`. The next release opens its own pull request.

| What you see | Where to look |
| --- | --- |
| many components wait for `step-ca` | its Secrets are missing: `scripts/step-ca.py init`, see [Keys and certificates](certificates.md) |
| a `Certificate` is not ready | `kubectl describe certificaterequest`: denied by a policy, or not covered by one |
| the certificate of the gateway is not ready | a DNS record does not point at the server, or the port 80 does not answer |
| `vps-bdd` failed, and `vps-api` waits for it | the logs of the migrations: see [A migration failed](../runbooks/failed-migration.md) |
| `ImagePullBackOff` | the registry refuses the server |
| a pod is killed with `OOMKilled`, or reads the disk without end | its memory limit is too small: it must hold the program itself, and not only its data |

When Flux itself does not work anymore, put its previous version back in
`kubernetes/components/flux/`, then install it again. In production the role reads the version on the
branch `kubernetes/production`, so this branch must have it first. Not verified in production.

```sh
git fetch
export VPS_HOST=<server>                     # and VPS_SSH_KEY, ~/.ssh/ovh_vps by default
scripts/install-collection.sh production     # the pinned release, not the working tree
uv run ansible-playbook -i inventories/production goabonga.vps.site -e flux_repair=true
```

## Ansible failed in the middle

The tasks before the failure are applied, and nothing is recorded: the next plan still shows what is
missing. The changes of SSH and of the firewall protect themselves: when no new connection works, the
server puts the previous settings back after two minutes.

If you are locked out for good, see [SSH access is lost](../runbooks/ssh-lost.md).

## Terragrunt messages

- `Backend initialization required`: the directory was used before a change of the backend. Run
  `terragrunt init -reconfigure` once.
- `Error acquiring the state lock`: another run is in progress, or was killed before it removed its lock.
  Look at *who* and *created* in the message, and at the running workflows. Only when nothing runs
  anymore, remove it with `terragrunt force-unlock <ID>`, with the ID of the message.

## No deployment appears

Look at the last run of the workflow `main`: its summaries say what each step decided.

- The `ci` or the `release` failed: the plans start only after both. When only the publication of the
  images failed, they start anyway.
- The commit type makes no release, or the objects of production do not change.
- The run only signed the commits, or `main` moved on meanwhile: it ends as a success without a release.
  Look at the run of the newer push, which does the work.
- The job `plans` started nothing: for multicz, what is deployed holds every change of `main`.
- `GH_PAT` has expired: there should be an issue about it.

## A push to main was refused at the end of an apply

The apply pushes its record to `main`. If somebody merged at the same time, this push is refused: the
change is **applied but not recorded**. So do not merge into `main` during an apply.

- Kubernetes: run the job again. It records the release on the new `main`.
- Ansible and Terragrunt: a new run finds nothing left to change, which is not the plan that you
  reviewed. So it should undo the merge and open a new pull request, whose apply records the deployment.
  Not verified.

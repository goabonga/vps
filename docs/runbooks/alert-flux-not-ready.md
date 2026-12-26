# Flux is not ready

**First: check that the site answers. This alert is often about the next version, while the previous one still
runs.**

| | |
| --- | --- |
| Identifier | `RB-alert-flux-not-ready` |
| Use it when | the alert `FluxNotReady` is on: an object of Flux is not ready for 20 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | [`diagnose`](../operations/run-a-runbook.md) to read. The repair is a commit |
| Impact | usually none: what runs goes on. What was deployed last is not there, or not whole |
| Duration | 10 minutes to read, estimated, then [about 30 minutes](go-back.md) to deploy a repair |
| Last verified | deduced from the code. Two failed deployments were repaired by a commit on 24 December 2026 ([#87](https://github.com/goabonga/vps/pull/87), [#88](https://github.com/goabonga/vps/pull/88)) |

## Check first

[Connect](index.md#connect), then read the messages of the lines that are not `True`:

```sh
kubectl -n flux-system get gitrepositories,ocirepositories,kustomizations,helmreleases
```

Start with the one that the others wait for: `dependency ... is not ready` only names another line.

## Steps

| What the message is about | What to do |
| --- | --- |
| `GitRepository/cluster`, the network or GitHub | GitHub does not answer: wait, what runs is not touched. See the [PCA](../continuity/business-continuity.md#when-a-provider-does-not-answer) |
| `GitRepository/cluster`, the signature | the branch holds a commit that the key of the pipelines did not sign. Expected between a merge and its approval. Otherwise **stop**: [GitHub is compromised](compromised-github.md) |
| `OCIRepository`, the registry | the same as GitHub: wait, then ask again as below |
| `vps-bdd` | [A migration failed](failed-migration.md) |
| a `Certificate`, `step-ca`, `step-issuer` | [Internal certificates](internal-authority.md) |
| a pod that does not start | [A pod restarts](pod-restarts.md) |
| a wrong file, a refused object | correct `kubernetes/` on `main`, or [go back](go-back.md) |

After a passing problem, Flux tries again by itself. To ask for a new look at the repository now:

```sh
kubectl -n flux-system annotate --overwrite gitrepository/cluster reconcile.fluxcd.io/requestedAt="$(date +%s)"
```

## It worked when

Every line of the first command is `True`.

## Go back

Nothing to undo here. A repair that makes it worse is [undone as a deployment](go-back.md).

## If it fails

The controllers of Flux themselves do not run (`kubectl -n flux-system get pods`): install them again, with
the commands at the end of [Flux did not finish](../operations/failures.md#flux-did-not-finish).

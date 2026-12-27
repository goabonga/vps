# A pod restarts

**First: read why the previous one stopped. The new one does not know.** [Connect](index.md#connect), then:

```sh
kubectl -n <namespace> describe pod <pod> | grep -A8 'Last State'
kubectl -n <namespace> logs <pod> --all-containers --previous --tail=50
```

| | |
| --- | --- |
| Identifier | `RB-pod-restarts` |
| Use it when | the column `RESTARTS` grows, or a pod is `CrashLoopBackOff`, `OOMKilled`, `ImagePullBackOff` or `Pending` |
| Who, access | the owner, with SSH on the server |
| Pipeline | [`restart`](../operations/run-a-runbook.md), with an approval |
| Impact | the service of this pod stops each time: there is only one of each |
| Duration | 5 minutes to know why, estimated. A repair in the files takes [about 30 minutes](go-back.md) to deploy |
| Last verified | memory limits were corrected this way on 24 December 2026 ([#88](https://github.com/goabonga/vps/pull/88)). The rest is deduced |

## Check first

```sh
kubectl get pods --all-namespaces --sort-by='.status.containerStatuses[0].restartCount' | tail -8
kubectl get events --all-namespaces --sort-by=.lastTimestamp | tail -20
```

## Steps

| You see | What to do |
| --- | --- |
| `OOMKilled`, or exit code 137 | the memory limit is too small, or the program leaks. Raise `limits.memory` of this container in `kubernetes/components/<name>/`, with a `fix(kubernetes)` commit. For a service of the application, in the `values` of its `release.yaml` |
| `ImagePullBackOff` | the registry does not answer, or refuses: wait, then see below. A wrong digest comes from the last commit: [go back](go-back.md) |
| `Pending` | `describe pod` says what is missing: memory to reserve, a volume, a node that is not ready |
| `ContainerCreating` that lasts, and a volume that is not found | a Secret is missing: `step-ca` and `openbao` need their scripts, see [Internal certificates](internal-authority.md) and [OpenBao](openbao.md) |
| `x509` or `certificate` in the logs | [Internal certificates](internal-authority.md) |
| an error of the program | [go back](go-back.md) if it follows a deployment, else repair it |

To start a pod again at once, instead of waiting for its delay, which grows up to 5 minutes:

```sh
kubectl -n <namespace> delete pod <pod>
```

To restart a whole component, with the kind and the name of what runs it, such as `deployment/api`:

```sh
kubectl -n <namespace> get <workload>
kubectl -n <namespace> rollout restart <workload>
kubectl -n <namespace> rollout status <workload> --timeout=300s
```

Or from GitHub, for the components that [`restart`](../operations/run-a-runbook.md) knows:

```sh
gh workflow run runbook -f runbook=restart -f environment=production -f component=api -f dry_run=false
```

Both keep the data: the volumes stay. **Never delete a `PersistentVolumeClaim` nor the `Cluster` of PostgreSQL:
their data would go away.**

## It worked when

`kubectl -n <namespace> get pod <pod>` shows every container ready, and `RESTARTS` does not change for 15 minutes.

## Go back

Nothing to undo for a restart. Do not repair by hand in the cluster: Flux puts back what its files say, and only a
commit lasts.

## If it fails

Everything restarts at once: look at the server, with `free -m`, `df -h /` and
`sudo journalctl -u k3s --since -30min`.

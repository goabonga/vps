# The memory is almost full

**First: find who takes it, with the commands below. Do not restart the server: the same thing would
come back.**

| | |
| --- | --- |
| Identifier | `RB-alert-memory-almost-full` |
| Use it when | the alert `MemoryAlmostFull` is on: less than 10% of the 8 GB is left for 10 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | [`restart`](../operations/run-a-runbook.md) of the component that takes it, with an approval |
| Impact | none at first. Then the kernel kills programs, and services restart |
| Duration | 10 to 30 minutes, estimated |
| Last verified | deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
free -m                                                            # the column "available" counts
kubectl top pods --all-namespaces --sort-by=memory | head -15
ps -eo rss,comm --sort=-rss | head -10                             # also what is not a pod
sudo journalctl -k --since "-1 day" | grep -i "out of memory"      # who was killed
```

## Steps

1. A pod takes much more than the others, or than usual (see the dashboard of the cluster in Grafana). Read its
   logs, then restart it. Use the kind and the name of what owns it:

    ```sh
    kubectl -n <namespace> get deployments,statefulsets
    kubectl -n <namespace> rollout restart deployment/<name>       # or statefulset/<name>
    ```

    PostgreSQL has neither: see [PostgreSQL is down](postgresql-down.md).

2. It started with the last deployment: [go back](go-back.md).
3. Every program is at its usual size: the server is too small for what it runs. Turn off what the visitors
   do not need. Removing `grafana.yaml` from `kubernetes/environments/production/kustomization.yaml`, then
   [deploying](../operations/deploy.md), loses nothing: Grafana keeps no data.

## It worked when

`free -m` shows more than 1000 in the column "available", and still does an hour later.

## Go back

A restart has nothing to undo. Put the line of `kustomization.yaml` back to have Grafana again.

## If it fails

When SSH itself is too slow to use, restart the server from the control panel of OVHcloud, as in
[Restart the server](restart-server.md).

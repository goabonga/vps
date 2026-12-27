# The disk fills up

**First: `df -h /`. Under 5% left, go straight to step 2: the pods will soon be stopped.**

| | |
| --- | --- |
| Identifier | `RB-alert-disk-almost-full` |
| Use it when | the alert `DiskAlmostFull` is on (less than 15% left for 15 minutes), or a program says `no space left on device` |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: what to delete is a decision |
| Impact | a full disk stops PostgreSQL, and k3s removes pods. Everything is on this disk of 75 GB |
| Duration | 15 to 30 minutes, estimated |
| Last verified | deduced from the code |

## Check first

[Connect](index.md#connect), then find what grows:

```sh
df -h /
df -i /                                    # the number of files has a limit too
sudo sh -c 'du -xsh /var/lib/rancher/k3s/agent/containerd /var/lib/rancher/k3s/storage/* /var/log/*' | sort -h | tail -20
```

## Steps

1. Know what you see. The directories of `storage/` have the name of their namespace and of their volume:

    | What is big | What it is | What limits it |
    | --- | --- | --- |
    | `agent/containerd` | the images of the containers | k3s removes the unused ones by itself when the disk is nearly full |
    | `storage/*_monitoring_*prometheus*` | the measures | 2 GB |
    | `storage/*_monitoring_*loki*` | the logs | 14 days, **no size** |
    | `storage/*_postgresql_*` | the database | **nothing**: the 5 GB of the volume are not enforced |
    | `/var/log/journal` | the journal of the system | the default of systemd |

2. Free some space without any loss. The images that nothing runs are downloaded again when they are needed:

    ```sh
    sudo k3s crictl rmi --prune
    sudo journalctl --vacuum-size=500M
    sudo apt-get clean
    ```

    > After the first command, a return to an earlier version needs the registries again.

3. When a pod writes logs without end, find it, then stop the cause: see [A pod restarts](pod-restarts.md).

    ```sh
    sudo du -h --max-depth=1 /var/log/pods | sort -h | tail -5
    ```

4. When PostgreSQL grows, see which part does. **Never delete a file of its volume by hand, above all in
   `pg_wal`: the database would be lost.**

    ```sh
    kubectl -n postgresql exec postgresql-1 -c postgres -- psql vps -c \
      "select pg_size_pretty(pg_database_size('vps')) as data, (select pg_size_pretty(sum(size)) from pg_ls_waldir()) as journal"
    ```

## It worked when

`df -h /` shows at least 20% left, and `kubectl get pods --all-namespaces` shows no pod `Evicted` or `Pending`.
The alert goes away within a minute or two.

## Go back

Nothing to undo. The pods that k3s stopped stay in the list. Remove them once you have read their logs, since the
one of a failed migration is among them:
`kubectl delete pods --all-namespaces --field-selector=status.phase=Failed`.

## If it fails

The disk is simply too small: a bigger offer is a decision and a cost, at OVHcloud. Meanwhile, lower
`retention_period` in `kubernetes/components/loki/loki.yaml`, and [deploy](../operations/deploy.md).

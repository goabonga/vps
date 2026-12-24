# PostgreSQL is down

**First: do not delete anything. Neither the object `Cluster` nor its volume: this loses the database, and in production
its copies are [off until somebody turns them on](../operations/backup.md#turn-it-on).**

| | |
| --- | --- |
| Identifier | `RB-postgresql-down` |
| Use it when | `postgresql-1` is not ready, or `https://api.goabonga.com/api/ready` answers 503 |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: a wrong step loses the data |
| Impact | the whole api answers 503. The page still opens |
| Duration | 5 to 15 minutes when a restart is enough, estimated |
| Last verified | that the data stays when the pod goes: `tests/postgresql`. The rest is deduced |

## Check first

[Connect](index.md#connect), then:

```sh
df -h /
kubectl -n postgresql get clusters.postgresql.cnpg.io,pods,persistentvolumeclaims,certificates
kubectl -n postgresql logs postgresql-1 -c postgres --tail=50
```

## Steps

1. The disk is full: [free some space](alert-disk-almost-full.md), then go to step 4.
2. The certificate is not ready: [A certificate is not renewed](alert-certificate-not-renewed.md).
3. No pod at all, or one that does not start: the operator says why.

    ```sh
    kubectl -n postgresql describe clusters.postgresql.cnpg.io postgresql | tail -30
    kubectl -n postgresql logs deployment/cloudnative-pg --tail=50
    ```

4. The pod is there but answers nothing: restart it. The operator makes it again on the same volume.

    ```sh
    kubectl -n postgresql delete pod postgresql-1
    kubectl -n postgresql get pods --watch           # until it is ready, then Ctrl-C
    ```

5. The logs speak of a damaged file (`invalid page`, `could not read block`, `PANIC`): **stop here**. Copy the
   volume before any attempt, while nothing writes in it: start the server in
   [rescue mode](ssh-lost.md#rescue-mode), and copy the directory `*_postgresql_*` of
   `/mnt/var/lib/rancher/k3s/storage` to another computer. It is the only way back while the copies are off. Once they are
   on, it still has what was written after the last one.

## It worked when

```sh
kubectl -n postgresql exec postgresql-1 -c postgres -- psql vps -c 'select now()'
curl -sS https://api.goabonga.com/api/ready
```

The first one prints a date, and the second one answers without an error.

## Go back

A restart has nothing to undo. A new major version of PostgreSQL is **not** undone by a revert.

## If it fails

The data is lost, or does not open anymore.

- **The copies are on**: [restore the last one](../operations/backup.md#restore-postgresql), from the computer that has
  `postgresql.key`. What is newer than it is lost: about 5 minutes, or 10 when one copy failed. In the ci, a lost volume
  took 20 seconds to come back.
- **They are off**, as in production until somebody [turns them on](../operations/backup.md#turn-it-on): nothing of this
  repository can bring the data back. Look at
  [what OVHcloud may keep](../continuity/disaster-recovery.md#what-ovhcloud-may-keep), which restores the whole server.

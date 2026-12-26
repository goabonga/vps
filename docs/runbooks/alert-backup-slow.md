# A copy is slow

**First: nothing is lost, the copies still work. Find whether it is slow since today, or a little more each week.**

| | |
| --- | --- |
| Identifier | `RB-alert-backup-slow` |
| Use it when | the alert `BackupSlow` is on: a copy of PostgreSQL or of OpenBao takes more than a minute, for 15 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: the cause decides, and the logs are not for a public page |
| Impact | none at first. After 4 minutes a copy is stopped, and counts as a failure |
| Duration | 10 minutes to read, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then look at the last copy and at the server. `<name>` is `postgresql` or `openbao`:

```sh
kubectl -n <name> get jobs
kubectl -n <name> logs job/<the last job> --all-containers --tail=50
uptime
kubectl top pods --all-namespaces --sort-by=cpu | head -10
```

## Steps

1. The logs say `attempt 1 failed`: the copy gave way to a migration, then started again. Nothing to do.
2. The server is busy: find which program takes the processor, and read its logs. See
   [A pod restarts](pod-restarts.md) if it starts again and again.
3. The copy itself is quick, and the sending is slow: the network or the storage of OVHcloud has a problem. Wait.
4. The size, in the line `copied bytes=`, grows each week: the database is too big for this way.
   [Backup and recovery](../operations/backup.md) says what comes next. It is a change of the project, to plan before a copy
   takes 4 minutes.

## It worked when

The column `DURATION` of `kubectl -n <name> get jobs` is under a minute, and the alert goes away with the next copy.

## Go back

Nothing to undo.

## If it fails

A copy that is stopped starts [A copy failed](alert-backup-failed.md). Do not make the copies less frequent to hide it: the
20 minutes of lost data would not be kept.

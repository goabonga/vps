# The last copy is too old

**First: check that the site answers. Only the copies are late: do not restart PostgreSQL nor OpenBao for this.**

| | |
| --- | --- |
| Identifier | `RB-alert-backup-too-old` |
| Use it when | the alert `BackupTooOld` is on: the last copy of PostgreSQL or of OpenBao that worked is more than 12 minutes old |
| Who, access | the owner, with SSH on the server. The computer that keeps `infra/.env`, if the access to the storage is the cause |
| Pipeline | [`diagnose`](../operations/run-a-runbook.md) to read. The rest by hand: the cause decides |
| Impact | none for the visitors. A disk lost now would lose more, and more than 20 minutes is not accepted |
| Duration | 10 to 20 minutes, estimated |
| Last verified | that the alert starts, and not while the copies are off: `tests/prometheus`. The rest is deduced from the code |

This alert is only on where the copies are: [Backup and recovery](../operations/backup.md) says whether production has them.

## Check first

[Connect](index.md#connect), then look at both. `<name>` is `postgresql` or `openbao`, as in the alert:

```sh
kubectl get cronjobs --all-namespaces
kubectl -n <name> get jobs,pods
```

- A job `<name>-backup-...` has failed: go to [A copy failed](alert-backup-failed.md).
- `LAST SCHEDULE` is more than 5 minutes ago: Kubernetes starts nothing. Go to step 1.
- A pod of the copy waits: go to step 2.

## Steps

1. Read why no job starts, at the end of the output. A copy that is still running holds the next one, and is stopped after
   4 minutes:

    ```sh
    kubectl -n <name> describe cronjob <name>-backup
    ```

2. Read why the pod waits:

    ```sh
    kubectl -n <name> describe pod -l app.kubernetes.io/name=<name>-backup | tail -20
    ```

    The Secret `backup-storage` is not found: External Secrets could not read it in OpenBao. See
    [OpenBao is sealed or lost](openbao.md).

3. Once the cause is repaired, wait for the next copy, 5 minutes at most, or start one:

    ```sh
    kubectl -n <name> create job by-hand --from=cronjob/<name>-backup
    kubectl -n <name> wait job/by-hand --for=condition=Complete --timeout=240s
    kubectl -n <name> delete job by-hand
    ```

## It worked when

This prints a time of less than 5 minutes ago, in UTC, and the alert goes away:

```sh
kubectl -n <name> get cronjob <name>-backup -o jsonpath='{.status.lastSuccessfulTime}{"\n"}'
```

## Go back

Nothing to undo.

## If it fails

Until a copy works, do nothing that could lose the data: no update of PostgreSQL nor of OpenBao, no restart of the server.
The copies that were already sent are still there: `scripts/backup.py list production <name>`.

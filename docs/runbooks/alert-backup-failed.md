# A copy failed

**First: look whether the next copy worked. One failure alone loses nothing: another copy starts every 5 minutes.**

| | |
| --- | --- |
| Identifier | `RB-alert-backup-failed` |
| Use it when | the alert `BackupFailed` is on: a job that copies PostgreSQL or OpenBao failed twice |
| Who, access | the owner, with SSH on the server. The computer that keeps `infra/.env`, if the access to the storage is the cause |
| Pipeline | [`diagnose`](../operations/run-a-runbook.md) to read. The rest by hand: the cause decides |
| Impact | none for the visitors. Up to 10 minutes of data could be lost instead of 5 |
| Duration | 5 minutes to read, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then read what failed. `<name>` is `postgresql` or `openbao`:

```sh
kubectl -n <name> get jobs
kubectl -n <name> logs job/<the job that failed> --all-containers --tail=50
```

The time of the last copy that worked:

```sh
kubectl -n <name> get cronjob <name>-backup -o jsonpath='{.status.lastSuccessfulTime}{"\n"}'
```

## Steps

1. Find the cause in the logs:

    | What they say | What to do |
    | --- | --- |
    | the database or OpenBao does not answer | [PostgreSQL is down](postgresql-down.md), or [OpenBao is sealed or lost](openbao.md) |
    | `attempt 1 failed`, and the next ones | something kept a table, such as a long migration: the next copy tries again |
    | `the copy has ... tables of ...` | nothing was sent. If the next copy says it too, the copies are not whole: **do not wait** |
    | `permission denied for database` | the database is new, and closed to the copies. The others are copied. From your computer: `scripts/backup.py open production` |
    | a certificate that is refused | [A certificate is not renewed](alert-certificate-not-renewed.md) |
    | `AccessDenied`, `InvalidAccessKeyId`, `403` | the storage refuses the access: see [Backup and recovery](../operations/backup.md) to give it again with `scripts/backup.py init` |
    | the storage does not answer | OVHcloud has a problem: wait, the next copy tries again |
    | nothing, and the job ended with `DeadlineExceeded` | it took more than 4 minutes: [A copy is slow](alert-backup-slow.md) |

2. Once a later copy worked, remove the job that failed. Kubernetes keeps the last one, and the alert stays on as long as it
   is there:

    ```sh
    kubectl -n <name> delete job <the job that failed>
    ```

## It worked when

The last copy that worked is less than 5 minutes old, and the alert goes away within a minute or two.

## Go back

Nothing to undo. The removal of a job removes its logs in the cluster, not the ones that Loki keeps.

## If it fails

`BackupTooOld` starts 12 minutes after the last copy that worked: follow [The last copy is too old](alert-backup-too-old.md).

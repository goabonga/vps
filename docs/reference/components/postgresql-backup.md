# postgresql-backup

A copy of the databases every 5 minutes, encrypted for the owner and sent to a bucket.

<!-- BEGIN component postgresql-backup -->

|  |  |
| --- | --- |
| Runs | postgresql `18.7-minimal-trixie`, rclone `1.76.1` |
| Waits for | [`postgresql`](postgresql.md), [`openbao`](openbao.md), [`external-secrets`](external-secrets.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql-backup/certificate.yaml), [`files/dump.sh`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql-backup/files/dump.sh), [`job.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql-backup/job.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql-backup/policies.yaml), [`secret.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql-backup/secret.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `backup_bucket` | `none` | `infra-ovh-backup` |
| `backup_endpoint` | `https://s3.gra.io.cloud.ovh.net` | `https://s3.gra.io.cloud.ovh.net` |
| `backup_host` | `s3.gra.io.cloud.ovh.net` | `s3.gra.io.cloud.ovh.net` |
| `backup_region` | `gra` | `gra` |
| `backup_suspended` | `true` | `false` |

<!-- END -->

A pod makes each copy, then goes away: `pg_dump`, the check of the file, the encryption, then `rclone`, which
sends it. See [Backup and recovery](../../operations/backup.md) to turn it on, and to restore.

- **It connects with the certificate of `backup.postgresql.svc`**, whose role reads everything and writes nothing.
- **The pod cannot decrypt what it sends.** It only has the certificate of the owner, not the key.
- **Its access to the buckets only adds files.** It comes from [openbao](openbao.md), through
  [external-secrets](external-secrets.md). Without it, the copies fail and the rest of the cluster does not care.
- The network only lets it reach the database, the DNS and the host of the buckets, on the port 443.
- It gives way to a migration: `pg_dump` is stopped as soon as a session waits for one of its locks, and starts
  again 10 seconds later, up to 4 times.
- **The databases of the application and of the accounts are copied one after the other**, in the same pod. One that
  cannot be copied does not stop the other, but the job fails, and the alert `BackupFailed` says it.
- Never two at once. One that is not over after 4 minutes is stopped, and counts as a failure.
- `backup_host` is the host of `backup_endpoint`: change them together.

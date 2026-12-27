# openbao-backup

A snapshot of OpenBao every 5 minutes, sent to a bucket.

<!-- BEGIN component openbao-backup -->

|  |  |
| --- | --- |
| Runs | openbao `2.7.4`, rclone `1.76.1` |
| Waits for | [`openbao`](openbao.md), [`external-secrets`](external-secrets.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao-backup/certificate.yaml), [`files/snapshot.sh`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao-backup/files/snapshot.sh), [`job.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao-backup/job.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao-backup/policies.yaml), [`secret.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao-backup/secret.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `backup_bucket` | `none` | `infra-ovh-backup` |
| `backup_endpoint` | `https://s3.gra.io.cloud.ovh.net` | `https://s3.gra.io.cloud.ovh.net` |
| `backup_host` | `s3.gra.io.cloud.ovh.net` | `s3.gra.io.cloud.ovh.net` |
| `backup_region` | `gra` | `gra` |
| `backup_suspended` | `true` | `false` |

<!-- END -->

A pod takes each snapshot, then goes away. See [Backup and recovery](../../operations/backup.md) to turn it on,
and to restore.

- **It connects with the certificate of `backup.openbao.svc`**, whose role may only take a snapshot.
- **OpenBao encrypts what it stores**, so a snapshot shows no secret without `seal.key`. It does show how many
  there are.
- Its access to the buckets only adds files. It comes from OpenBao itself, but a restoration does not need it:
  the owner has another one.
- The network only lets it reach OpenBao, the DNS and the host of the buckets, on the port 443.
- `backup_host` is the host of `backup_endpoint`: change them together.

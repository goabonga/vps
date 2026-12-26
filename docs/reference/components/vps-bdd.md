# vps-bdd

The migrations of the database, which run before the api.

<!-- BEGIN component vps-bdd -->

|  |  |
| --- | --- |
| Runs | vps-bdd `0.1.0` |
| Waits for | [`vps`](vps.md), [`step-issuer`](step-issuer.md), [`postgresql`](postgresql.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-bdd/certificate.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-bdd/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-bdd/source.yaml) |

<!-- END -->

A job creates and changes the tables of [postgresql](postgresql.md), once for each release of its chart.
[vps-api](vps-api.md) waits for it.

- It shows the certificate of `bdd.vps.svc` to PostgreSQL, and checks the one of PostgreSQL. There is
  no password.
- Nothing calls it. It only reaches the DNS of the cluster and PostgreSQL.
- The migrations of a release run in one transaction. The job is tried three times, in 4 minutes at most.
  When it fails, the database stays as it was, and so does the api.
- The job stays with its logs until the next release: `kubectl -n vps logs job/vps-bdd`.
- **It only goes forward.** Going back to a previous release runs nothing.

[Change the database](../../operations/migrations.md) tells how to add a table, and what to do when a migration
fails.

There is no table for the application yet: the first migration only starts the history.

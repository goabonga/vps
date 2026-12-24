# cloudnative-pg

The operator that runs PostgreSQL, limited to the namespace `postgresql`.

<!-- BEGIN component cloudnative-pg -->

|  |  |
| --- | --- |
| Runs | cloudnative-pg `0.30.0` |
| Waits for | [`cilium`](cilium.md) |
| When its files go away | it stays in the cluster |
| Files | [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cloudnative-pg/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cloudnative-pg/policies.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cloudnative-pg/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cloudnative-pg/source.yaml) |

<!-- END -->

Without its definitions the database would go away: they stay when the files do.
A new release of the operator does not restart the database.

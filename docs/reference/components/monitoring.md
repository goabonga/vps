# monitoring

The namespace of what measures the server and keeps its logs, closed by default.

<!-- BEGIN component monitoring -->

|  |  |
| --- | --- |
| Runs | none of its own |
| Waits for | [`cilium`](cilium.md) |
| When its files go away | it stays in the cluster |
| Files | [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/monitoring/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/monitoring/policies.yaml) |

<!-- END -->

Nothing goes in or out, except to the DNS of the cluster, but what each component of the namespace
allows.

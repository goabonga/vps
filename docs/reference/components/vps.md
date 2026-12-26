# vps

The namespace of the application, closed by default, whose routes may use the public gateway.

<!-- BEGIN component vps -->

|  |  |
| --- | --- |
| Runs | none of its own |
| Waits for | [`cilium`](cilium.md) |
| When its files go away | it stays in the cluster |
| Files | [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps/policies.yaml) |

<!-- END -->

Nothing goes in or out, except to the DNS of the cluster, but what each service allows.

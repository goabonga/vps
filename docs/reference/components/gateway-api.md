# gateway-api

The standard definitions of the Gateway API, at the release that Cilium supports.

<!-- BEGIN component gateway-api -->

|  |  |
| --- | --- |
| Runs | gateway-api `v1.6.1` |
| Waits for | nothing |
| When its files go away | it stays in the cluster |
| Files | [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway-api/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway-api/source.yaml) |

<!-- END -->

Removing them would remove every gateway and every route: they stay when their files go away.
Change their version only together with the one of [cilium](cilium.md).

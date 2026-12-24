# cilium

The network of the cluster, its network policies, its load balancers and its gateways.

<!-- BEGIN component cilium -->

|  |  |
| --- | --- |
| Runs | cilium `1.20.6` |
| Waits for | [`flux`](flux.md), [`gateway-api`](gateway-api.md) |
| When its files go away | it stays in the cluster |
| Files | [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cilium/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cilium/source.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `cilium_devices` | `[enp+, tun0]` | `[ens3, tun0]` |

<!-- END -->

The [cilium](../roles/cilium.md) role installs it once, because nothing runs without a network.
Flux takes it over without a restart, and upgrades it.

- It replaces kube-proxy, and reaches the API of the cluster on the address of the node itself.
- `nodeIPAM` lets a load balancer have the address of the server. This is how the public
  [gateway](gateway.md) answers on the ports 80 and 443.
- `cilium_devices` names the interfaces that reach the services of the cluster: the one of the
  Internet and `tun0`, the VPN.
- When an upgrade fails, Flux goes back to the previous release by itself. It does not try again
  before the files change.

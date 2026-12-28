# openshell

The gateway of OpenShell: it starts AI agents in sandboxes, and only opens to each one the network and the credentials that its policy gives.

<!-- BEGIN component openshell -->

|  |  |
| --- | --- |
| Runs in | development only |
| Runs | openshell `0.1.14` |
| Waits for | [`cert-manager`](cert-manager.md), [`agent-sandbox`](agent-sandbox.md) |
| When its files go away | it stays in the cluster |
| Files | [`authority.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/authority.yaml), [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/certificate.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/source.yaml) |

<!-- END -->

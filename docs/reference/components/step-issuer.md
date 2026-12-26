# step-issuer

The issuer `internal`: it has step-ca sign the requests of cert-manager, for each namespace its own names.

<!-- BEGIN component step-issuer -->

|  |  |
| --- | --- |
| Runs | step-issuer `0.12.1` |
| Waits for | [`cert-manager`](cert-manager.md), [`step-ca`](step-ca.md), [`step-issuer-definitions`](step-issuer-definitions.md) |
| When its files go away | it stays in the cluster |
| Files | [`access.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer/access.yaml), [`issuer.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer/issuer.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer/network.yaml), [`policy.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer/policy.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer/release.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `step_ca_key_id` | read in the cluster | `gEqlgMPnMvBespVGe6ZF8Muh4rAaEFb7Ad6v1KOakQk` |
| `step_ca_root` | read in the cluster | set |
| `step_issuer_pages` | `["grafana.dev.goabonga.com"]` | `["grafana.goabonga.com"]` |

<!-- END -->

Two gates protect a signature:

1. [step-ca](step-ca.md) only signs names of the cluster, in the namespaces that it knows, and the pages of
   the VPN. But it does not know which namespace asks.
2. The policy `internal` only allows `<service>.<namespace>.svc` in the namespace that asks. So a
   namespace cannot get the name of a service of another one. The [gateway of the VPN](gateway-vpn.md) has a
   policy of its own here, for the pages of `step_issuer_pages`.

It also puts the root in the ConfigMap `internal-ca`, key `ca.crt`, of every namespace.

Its first certificate is its own: a component that names `step-issuer` in its `dependsOn` starts
once the issuer really works.

# external-secrets

Copies the secrets of an application from OpenBao into its namespace.

<!-- BEGIN component external-secrets -->

|  |  |
| --- | --- |
| Runs | external-secrets `3.0.0` |
| Waits for | [`step-issuer`](step-issuer.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-secrets/certificate.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-secrets/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-secrets/policies.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-secrets/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-secrets/source.yaml) |

<!-- END -->

The store of an application connects to [openbao](openbao.md) with the certificate of this
application, so it only reads its secrets. External Secrets has no certificate of its own there,
and reads nothing for itself.

- Stores of the whole cluster are off: they would give the secrets of an application to the others.
  So are the objects that write or make secrets.
- When OpenBao does not answer, what is already copied stays.
- **Its controller may read and write the Secrets of every namespace.** This is its work, and the
  rights of Kubernetes cannot narrow it. The network only lets it reach OpenBao, the DNS and the
  API server.

Not in mutual TLS: the probes of the kubelet, and the calls of the API server to the webhook. The
measures are in clear, so nothing can reach them.

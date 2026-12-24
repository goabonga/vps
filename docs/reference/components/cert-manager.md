# cert-manager

Asks for certificates, renews them and puts them in Secrets. approver-policy refuses the ones that no policy allows, trust-manager copies the authorities to trust into the namespaces.

<!-- BEGIN component cert-manager -->

|  |  |
| --- | --- |
| Runs | cert-manager `v1.22.0`, cert-manager-approver-policy `v0.29.0`, trust-manager `v0.26.0` |
| Waits for | [`flux`](flux.md), [`gateway-api`](gateway-api.md), [`cilium`](cilium.md) |
| When its files go away | it is removed |
| Files | [`approval.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cert-manager/approval.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cert-manager/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cert-manager/policies.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cert-manager/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/cert-manager/source.yaml) |

<!-- END -->

cert-manager approves nothing by itself: its own approver is off. approver-policy only approves
a request that a `CertificateRequestPolicy` allows, and only when cert-manager wrote it.

| Policy | What it allows |
| --- | --- |
| `internal`, in [step-issuer](step-issuer.md) | the names of a service, in its own namespace |
| `gateway`, in [gateway](gateway.md) | the names of the public gateway, from the issuer of the environment |
| `trust-manager-policy`, from its chart | the certificate of trust-manager itself |

A request that a policy refuses is denied. One that no policy covers waits. To know why:

```sh
kubectl describe certificaterequest --namespace <namespace>
```

An `Issuer` that a namespace makes for itself is covered by no policy: a component that needs
another issuer brings its own policy.

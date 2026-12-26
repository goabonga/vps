# gateway

The entrance from the Internet, at the address of the server, with its certificate.

<!-- BEGIN component gateway -->

|  |  |
| --- | --- |
| Runs | none of its own |
| Waits for | [`cert-manager`](cert-manager.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway/certificate.yaml), [`gateway.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway/gateway.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway/policies.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `gateway_issuer` | `self-signed` | `letsencrypt-production` |
| `gateway_names` | `["vps.test", "www.vps.test", "api.vps.test"]` | `["goabonga.com", "www.goabonga.com", "api.goabonga.com"]` |

<!-- END -->

The Gateway `public`, in the namespace `gateway`, listens on two ports:

- **80** redirects to HTTPS, and answers the challenges of Let's Encrypt. Nothing else.
- **443** serves the routes of the namespaces that have the label `public-gateway: allowed`. The
  routes of the other ones are refused.

The certificate holds the names of `gateway_names`, from the issuer `gateway_issuer`. While it
waits, HTTPS does not answer, but the rest of the deployment goes on.

In development no name is public: the certificate is self-signed.

The gateway is not a pod: Cilium answers at the address of the node. It calls the services in
TLS and checks their certificate, but Cilium 1.20 has none to show. So the network policy of a
service is what proves that the gateway calls: it must let in the entity `ingress`, and nothing
else.

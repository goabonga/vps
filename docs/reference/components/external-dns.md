# external-dns

Gives the pages of the VPN their names, in the DNS of the server.

<!-- BEGIN component external-dns -->

|  |  |
| --- | --- |
| Runs | external-dns `v0.24.0`, ghostunnel `v1.12.0-distroless` |
| Waits for | [`gateway-vpn`](gateway-vpn.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it is removed |
| Files | [`access.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-dns/access.yaml), [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-dns/certificate.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-dns/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-dns/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/external-dns/release.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `external_dns_webhook_address` | `10.8.0.1` | `10.8.0.1` |

<!-- END -->

It reads the routes of the [gateway of the VPN](gateway-vpn.md), and tells their names to the role
[`dns`](../roles/dns.md#the-names-of-the-cluster). A new page has its name about a minute after its route, and
loses it with it.

- **Only the routes that the gateway `vpn` accepts are read.** A route of the public gateway, or of a namespace
  without the label `vpn-gateway: allowed`, gives no name.
- **It holds no secret of a DNS provider**, and changes nothing in the public DNS.
- It reads the routes, the gateways of the namespace `gateway` and the list of the namespaces. It writes nothing in
  the cluster.
- It reaches the API and the webhook, and nothing reaches it.

## How it proves who it is

external-dns cannot show a certificate to a webhook. A second container, ghostunnel, does it: external-dns calls
it on `127.0.0.1`, and it calls the server in TLS. [step-ca](step-ca.md) signs both ends:

| Secret | Who uses it |
| --- | --- |
| `external-dns-tls` | ghostunnel. The webhook only accepts the name `external-dns.external-dns.svc` |
| `webhook-tls` | the webhook. The server copies it out of the cluster every minute, with the access of k3s |

## When the server does not answer

external-dns stops, and Kubernetes starts it again, after 5 minutes at most. Flux then says that the component is
not ready, and [an alert](../../runbooks/alert-flux-not-ready.md) follows after 20 minutes. The DNS goes on with the names it has.

This is why **the server is deployed before the cluster**: without the webhook, this component never gets ready.

# gateway-vpn

The entrance for the devices of the VPN, at an address of its own that nobody else reaches.

<!-- BEGIN component gateway-vpn -->

|  |  |
| --- | --- |
| Runs | none of its own |
| Waits for | [`letsencrypt`](letsencrypt.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it is removed |
| Files | [`address.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway-vpn/address.yaml), [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway-vpn/certificate.yaml), [`gateway.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/gateway-vpn/gateway.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `vpn_gateway_address` | `10.8.0.254` | `10.8.0.254` |
| `vpn_gateway_names` | `["grafana.dev.goabonga.com", "auth.admin.dev.goabonga.com"]` | `["grafana.goabonga.com", "auth.admin.goabonga.com"]` |
| `vpn_network` | `10.8.0.0/24` | `10.8.0.0/24` |
| `vpn_public_duration` | `24h` | `2160h` |
| `vpn_public_issuer` | set | set |
| `vpn_public_name` | `auth.dev.goabonga.com` | `auth.goabonga.com` |

<!-- END -->

The Gateway `vpn`, in the namespace `gateway`, serves the routes of the namespaces that have the label
`vpn-gateway: allowed`, in HTTPS only. The public [gateway](gateway.md) asks for another label: a route that is
written for the wrong one is refused.

**No interface has its address.** Cilium answers for it, to the calls that come from the network of the VPN and
to the pods. It is not the address of the server in the VPN, where SSH and the API of the cluster are. The VPN
gives its lowest free address to a new device, so this one, the last, would only go to the 253rd.

`tests/gateway-vpn` checks with a real device, and with somebody who is not in the VPN, that:

- the public address answers 404 to a name of the VPN, also when it is sent there on purpose. On the port 80 it
  redirects, as it does for every name;
- the address of the VPN does not answer to who is not in the VPN, even with the address of a device;
- no port of the server leads to it.

The pods are not limited by this address: their network policies are.

## The certificate

It holds the names of `vpn_gateway_names`, and comes from [step-ca](step-ca.md). No public DNS and no public log
knows these names.

Two gates protect a signature, as for the services:

1. step-ca only signs the exact names of `step_ca_pages`, and only to serve: nobody can call a service with them.
2. The policy `gateway-vpn` only allows them in the namespace `gateway`. The other namespaces keep their own names.
   It is in [step-issuer](step-issuer.md), to be ready before the gateway asks: cert-manager waits for an hour after
   a refusal.

The gateway does not use ACME: step-ca would then have to find each name and call it, and the names that
it gives by ACME are the ones of the devices.

**One name is different**: `vpn_public_name`, the one of [the accounts](vps-auth.md). It never changes, and may be public
one day, so in production its certificate comes from [Let's Encrypt](letsencrypt.md), and every device trusts it. In
development it comes from step-ca, as the others. With Let's Encrypt, its public record must lead to the server, because
the proof goes through the port 80 there. This name is then in the public DNS and in the logs of the certificates, and a stranger learns that it
answers 404. While the certificate waits, the other names answer.

For the other names, a device must [trust the root](../../operations/vpn.md#trust-the-pages-of-the-vpn) of the environment, and
[find the address](../../operations/vpn.md#open-a-page-of-the-vpn) of the gateway.

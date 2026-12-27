# Network

## Three circles

```mermaid
flowchart LR
  internet(("Internet"))
  device["a device of the VPN"]
  subgraph host["The server"]
    fw{"firewall"}
    ssh["SSH, 22"]
    vpn["OpenVPN, 1194/udp"]
    api["API of k3s, 6443"]
    gw["public gateway, 80 and 443"]
    vgw["gateway of the VPN, 443"]
    subgraph pods["cluster"]
      ssr["page"]
      vapi["api"]
      acc["accounts"]
      graf["Grafana"]
      inner["everything else"]
    end
  end
  internet --> fw
  fw --> ssh
  fw --> gw
  fw --> vpn
  device -. "tunnel" .-> vpn
  vpn -- "10.8.0.1" --> api
  vpn -- "10.8.0.254" --> vgw
  gw --> ssr
  gw --> vapi
  gw --> acc
  vgw --> acc
  vgw --> graf
```

| From where | What answers |
| --- | --- |
| The Internet | SSH (keys only), the web on 80 and 443, OpenVPN |
| A device of the VPN | the same, and every port of the host at `10.8.0.1`, such as the API of the cluster. The gateway of the VPN at `10.8.0.254` |
| Inside the cluster | what the network policies open, service by service |

**A page of the VPN is not on the Internet with a password: it does not answer there.** Its gateway has another
address, takes other routes, and refuses the calls that do not come from the VPN, from a pod or from the server
itself. Grafana and the console of the accounts are there: see [gateway-vpn](../reference/components/gateway-vpn.md).

## The host

The [firewall](../reference/roles/firewall.md) role owns one table of nftables. It closes what is
not listed, and trusts the VPN and the containers. The range of NodePorts, 30000 to 32767, stays
closed too, although Kubernetes opens one for each load balancer.

## The cluster

[Cilium](../reference/components/cilium.md) replaces four things that k3s would bring: the network
(flannel), kube-proxy, the network policies, and the entrance (ServiceLB and Traefik).

The namespaces of the application and of the monitoring are closed by default: a pod only reaches
the DNS. Each service then opens what it needs, by the labels of the pods.

## The public gateway

```mermaid
sequenceDiagram
  participant B as Browser
  participant G as Gateway (Cilium)
  participant S as Service
  B->>G: https://api.goabonga.com, certificate of Let's Encrypt
  G->>S: TLS, checks the internal certificate of the service
  Note over G,S: the network policy only lets the gateway in
  S-->>G: answer
  G-->>B: answer
```

- The port 80 only redirects, and answers the challenges of Let's Encrypt.
- A namespace must carry the label `public-gateway: allowed` before its routes are accepted. The one of the accounts has
  `public-auth-gateway: allowed` instead, for their name only: their console stays in the VPN.
- The gateway cannot show a certificate of its own to a service. The network policy of the service
  is what proves who calls.

The steps to publish a service are in
[Add to the project](../operations/extend.md#publish-a-service-on-the-internet).

## Names

| Name | What it is |
| --- | --- |
| `goabonga.com` | the page |
| `www.goabonga.com` | leads to the page |
| `api.goabonga.com` | the api |
| `auth.goabonga.com` | the accounts, on the Internet and in the VPN |
| the ones of `vpn_gateway_names` | the pages of the VPN. No public DNS has them |
| `<name>.vpn.goabonga.com` | a device of the VPN, for the other devices only |

The DNS records are made by hand at the provider: nothing in the repository manages them. In
development the names are `vps.test`, `www.vps.test`, `api.vps.test` and `grafana.dev.goabonga.com`, which
no public DNS knows.

### The names of the VPN

The [dns](../reference/roles/dns.md) role answers the devices, at `10.8.0.1`. The Internet and the pods get no
answer there, and the public DNS does not know these names. The menu of the VPN gives the ones of the devices,
[external-dns](../reference/components/external-dns.md) the ones of the pages.

| Who | What they can do with a name |
| --- | --- |
| Whoever has a key of the [menu](../operations/vpn.md#who-may-manage-the-devices) | give any free name of the domain to a device |
| A device, stolen or not | ask for the names it knows or guesses, and answer under the ones it was given. It cannot give itself one, nor take the one of another device |
| Who can write a route in a namespace with the label `vpn-gateway: allowed` | take any name of `goabonga.com` for the devices, `www.goabonga.com` included, toward the gateway of the VPN. Not the one of a device |
| Another pod | nothing: the webhook only accepts the certificate of external-dns |
| The provider of the server | see the other names that a phone on Android asks, as it forwards them |

A stolen device keeps its names until it is [removed](../runbooks/vpn.md). Until then, who opens one of them
reaches the thief: a name says where a device is, only a certificate or a key says who it is.

A page that takes a public name still needs a certificate for it. step-ca only signs the exact names of
`step_ca_pages`, so a browser warns. Who has taken the whole cluster has more:
[what this trust gives](../operations/vpn.md#what-this-trust-gives).

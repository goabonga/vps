# dns

Answers the DNS questions of the devices of the VPN: the names of the devices, the ones of the pages of the
cluster, then every other name.

It runs dnsmasq from the package `dnsmasq-base`, which has no service of its own. The role adds one,
`goabonga-vps-dns`, with an account that has no right but to listen on the port 53. The DNS of the host does
not change, and `systemd-resolved` keeps its address, `127.0.0.53`.

- **Only the questions that arrive by the VPN are answered.** The interface decides, not the address: the
  Internet and the containers of the cluster get nothing, even without the firewall.
- **Our names are never asked elsewhere.** A question about `dns_local_domains` is answered from the files. A
  name that is not there does not exist, whatever the public DNS says.
- **Every other name is forwarded** to the resolver of the host, and nothing is written about it.
- **A changed file is read at once**: dnsmasq watches the directories. Nothing reloads it, so whoever writes a
  name needs no right over the server.

## Why the other names are forwarded

A phone on Android sends all its questions to the DNS of its VPN. If the server refused the ones that are not
about us, the phone would have no Internet while the VPN is on.

This has a price: the server, and the DNS of its provider behind it, see the names that such a phone asks. The
recent clients of the other systems only send the ones of `openvpn_dns_domain`:
see [VPN](../../operations/vpn.md#what-a-device-needs).

## The names of the cluster

With `dns_published_domain`, a second service lets [external-dns](../components/external-dns.md) publish names:
`goabonga-vps-dns-webhook`, a small program in Python without any dependency.

**The cluster can take any name of this domain.** A new page then needs no change here. It is also a trust: who
takes the cluster can lead the devices to it under a public name, `www` or the domain itself included. What
stays out of its reach:

- the domains of `dns_local_domains`, so the names of the devices;
- the names outside of `dns_published_domain`;
- any other address than `dns_published_address`, and any other record than `A`;
- more than 100 names.

What is refused is written once in its journal, and the other names go on.

**A published name hides the public one**, for the devices only. dnsmasq does not forward the questions about it
anymore, nor about what is under it. The domain itself is the exception: the names under it are still forwarded.

The webhook listens on `dns_webhook_address`, for the pods only. The caller shows a certificate of the internal
authority with the name of external-dns, or gets nothing. The program has its own account, no capability, and
writes in `/var/lib/goabonga-vps-dns` only.

| Service | What it does |
| --- | --- |
| `goabonga-vps-dns-webhook` | receives the names, and writes them |
| `goabonga-vps-dns-certificate` | each minute, copies the certificate of the webhook out of the cluster, and starts it. Until then the webhook does not run |
| `goabonga-vps-dns-reload` | has dnsmasq read which questions stay here, when that changes |

**dnsmasq does not need them.** It keeps the names when the webhook or the cluster stops, and after a restart.

To take all of these names away, remove the component `external-dns` from the environment first, then empty
`dns_published_domain`. The other way round, external-dns stops when it calls a webhook that is not there.

## Variables

<!-- BEGIN role dns -->

### `dns_interface`

str, `""` by default.

- The interface that the questions come from. It may not exist yet.
- A question that comes from another one gets no answer, even at the same address.
- Emptying it leaves the server of a previous run in place.

### `dns_local_domains`

list of str, `[]` by default.

- The domains that are only answered from the files. A name that is not there does not exist, whatever the public DNS says.

### `dns_hosts_directories`

list of str, `[]` by default.

- The directories of the files that give the names, in the format of `/etc/hosts`. The role creates the missing ones, which only root can then write to.
- The files whose name starts with a dot are not read.

### `dns_upstreams`

list of str, `["127.0.0.53"]` by default.

- The IPv4 addresses of the servers that answer for every other name. By default, the resolver of the host.

### `dns_published_domain`

str, `""` by default.

- The domain where the cluster of this host can publish names, with external-dns. It can take any name of this domain, the public ones too, and the domain itself. The devices are then led to `dns_published_address`.
- The names of `dns_local_domains` stay out of its reach.
- Empty, nothing listens for external-dns. Emptying it takes the names away, and leaves what a previous run installed in place.

### `dns_published_address`

str, `""` by default.

- The only IPv4 address that these names can lead to.

### `dns_webhook_address`

str, `""` by default.

- The IPv4 address of the host that external-dns calls. It may not exist yet.

### `dns_webhook_port`

int, `9853` by default.

- The TCP port that external-dns calls.

### `dns_webhook_network`

str, `"10.42.0.0/16"` by default.

- The only IPv4 network that can call this port, the one of the pods. The caller must also show the certificate of external-dns.

<!-- END -->

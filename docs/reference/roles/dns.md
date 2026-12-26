# dns

Answers the DNS questions of the devices of the VPN: the names of the devices, then every other name.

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

<!-- END -->

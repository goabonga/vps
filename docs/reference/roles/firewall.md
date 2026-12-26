# firewall

Closes every port of the host but the given ones, over IPv4 and IPv6. The rules are in a table
of nftables that belongs to the role, `inet goabonga_vps`. The tables of other programs, such
as Cilium, stay as they are.

Both environments open the same ports:

| Port | For |
| --- | --- |
| 22/tcp | SSH |
| 80/tcp, 443/tcp | the web, through the public gateway |
| 1194/udp | the VPN |

Two kinds of interfaces are trusted, which means not filtered: `tun0`, the VPN, and `lxc*`, the
containers of the cluster. Without the second one the containers cannot call the API of the
cluster, and do not start. What they may do is decided by their network policies.

As with the [ssh](ssh.md) role, the host puts the previous rules back by itself when no new
connection succeeds within the delay. The rules are only kept for the next boot after this
connection, so a reboot undoes a bad change too.

A connection that is already open when its port closes stays open.

## The limit of one address

On the ports of `firewall_limited_tcp_ports`, the web in both environments, one address opens at most
`firewall_limit_burst` connections at once, then `firewall_limit_rate` more in each second. With the
default values this is 300, then 600 in a minute, for the ports 80 and 443 together. In IPv6 the limit
is for the /64 network, because one device can use all of its addresses.

- The connections over the limit get no answer. A browser tries again by itself, so a busy office
  waits for a second rather than seeing an error.
- Only the start of a connection is looked at: an open connection is never cut.
- SSH and the VPN are not limited. The role refuses the port 22 and the one that Ansible connects to,
  and what comes from the host, the VPN or the containers passes before the limit.
- The kernel follows 16384 addresses for each of IPv4 and IPv6. When there are more, the new ones are
  let in without a limit.

It counts the new connections, and not the open ones: Cilium takes the connections of the public
gateway out of the tracking of the kernel, so nftables cannot know how many are open.
[Floods](../../operations/floods.md) says what this protects, and how to change or undo it.

## Variables

<!-- BEGIN role firewall -->

### `firewall_enabled`

bool, `false` by default.

- Whether the role manages the firewall.
- Setting it back to false leaves the rules of a previous run in place.

### `firewall_tcp_ports`

list of int, `[22]` by default.

- The TCP ports open to everyone.
- Without the port that Ansible connects to, the change is undone, unless the connection comes from a trusted interface.

### `firewall_udp_ports`

list of int, `[]` by default.

- The UDP ports open to everyone.

### `firewall_limited_tcp_ports`

list of int, `[]` by default.

- The ports of `firewall_tcp_ports` that limit the new connections of one address. In IPv6 the limit is for the /64 network of the address.
- The port 22 and the one that Ansible connects to are refused here. What comes from the host or from a trusted interface is not limited, and an open connection is never cut.
- An empty list removes the limit.

### `firewall_limit_burst`

int, `300` by default.

- How many new connections one address can make at once. The ones over the limit get no answer, and a browser tries again by itself.
- An office or a mobile operator may put many people behind one address.

### `firewall_limit_rate`

int, `10` by default.

- How many new connections an address gets back in each second, up to `firewall_limit_burst`.

### `firewall_limit_callers`

int, `16384` by default.

- How many addresses are followed at the same time, for each of IPv4 and IPv6. It bounds the memory of the kernel. The next addresses are not limited.

### `firewall_trusted_interfaces`

list of str, `[]` by default.

- The interfaces whose traffic is not filtered. They may not exist yet.
- A final `*` matches every name that starts the same way.

### `firewall_rollback_delay`

int, `120` by default.

- How long the host waits, in seconds, before it puts the previous rules back by itself.

<!-- END -->

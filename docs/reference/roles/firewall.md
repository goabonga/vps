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

### `firewall_trusted_interfaces`

list of str, `[]` by default.

- The interfaces whose traffic is not filtered. They may not exist yet.
- A final `*` matches every name that starts the same way.

### `firewall_rollback_delay`

int, `120` by default.

- How long the host waits, in seconds, before it puts the previous rules back by itself.

<!-- END -->

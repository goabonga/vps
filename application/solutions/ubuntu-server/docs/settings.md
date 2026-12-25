# Settings

All of them are changed in `inventory/hosts.yml`, under `vars`. Do not change the roles: your next
update will be simpler.

| Variable | Default | Role |
| --- | --- | --- |
| `admin_user` | `admin` | the administration account |
| `admin_key` | your `id_ed25519.pub` | the public key that opens it |
| `firewall_tcp_ports` | `[22]` | the TCP ports open to everybody |
| `firewall_udp_ports` | `[]` | the UDP ports open to everybody |
| `firewall_ssh_per_minute` | `20` | new SSH connections by minute and by address |
| `updates_reboot` | `false` | reboot alone when an update needs it |
| `updates_reboot_time` | `"04:30"` | the time of this reboot |
| `net_delay` | `180` | seconds before the server goes back |

## SSH

`ssh_settings` holds the keywords of `sshd_config`. If you define it again, copy the whole
dictionary of `roles/ssh/defaults/main.yml`: Ansible does not merge the two.

The port stays 22. Another one makes less noise in the logs, not less risk.

## Kernel

`kernel_settings` works in the same way. If IPv6 is disabled on your server, remove the lines
`net.ipv6`: they would be refused.

## Firewall and Docker

The rules live in a table of their own, `inet harden`, and do not touch the ones of Docker. Beware:
**a port that Docker publishes is open to everybody**, even when it is not in `firewall_tcp_ports`,
because it goes through another chain. Publish your containers on `127.0.0.1`, behind a web server.

## sudo without a password

The administration account has no password, so `sudo` does not ask for one. Whoever has your private
key is the master of the server. Protect it with a passphrase, or use a hardware key
(`ssh-keygen -t ed25519-sk`, which `admin_key` accepts).

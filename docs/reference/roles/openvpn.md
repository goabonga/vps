# openvpn

Runs an OpenVPN server that gives access to the host. The traffic of the devices to the Internet
does not go through it.

The devices are not in the inventory. They are managed on the host, through SSH, with the
account `vpn`. This account opens one menu and nothing else: no shell, no copy of files, no
tunnel. By default the keys that open it are the ones of the account that Ansible connects with.

The role creates the keys of the server on the host, once. They never leave it: they are neither
in the repository nor in the pipelines. Everything is in `/etc/openvpn/goabonga-vps`.

- **A device is allowed while its file exists** in the directory `allowed`. The server
  reads it at each connection, so nothing restarts when a device comes or goes.
- **A name that is removed cannot come back by itself.** Each certificate has a name with a random
  end that is never used twice. The certificate of a removed device stays refused, even
  when a new device takes the same name.
- **The acceleration of the kernel is off** (`disable-dco`). With it, Cilium does not see the
  traffic of the devices, which then cannot reach a service of the cluster.

## Variables

<!-- BEGIN role openvpn -->

### `openvpn_host`

str, `""` by default.

- The name or the address that the devices connect to.
- Emptying it leaves the server of a previous run in place.

### `openvpn_port`

int, `1194` by default.

- The UDP port of the server.

### `openvpn_network`

str, `"10.8.0.0/24"` by default.

- The IPv4 network of the VPN, from `/16` to `/29`. The server has its first address.
- Do not change it once devices exist, they keep the address they were given.

### `openvpn_admin_keys`

list of str, `[]` by default.

- The public SSH keys, without options, that can manage the devices.
- Empty, the ones of the account that Ansible connects with.

<!-- END -->

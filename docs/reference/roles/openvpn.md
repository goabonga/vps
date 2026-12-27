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
- **A new device has its own name in the DNS**, under `openvpn_domain`, and can have others. They are in its
  file, and the program writes them for the DNS server in `names/devices`. A name belongs to one device, is
  one word under the domain, and goes away with its device.
- **The devices ask the server for the names of `openvpn_dns_domain`**, when it is set. The server says it
  when they connect: their profile does not change. The role [dns](dns.md) answers them.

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

### `openvpn_domain`

str, `""` by default.

- The domain under which each new device has its own name, such as `vpn.example.com`. A device that exists gets none by itself.
- The names are managed in the menu, and written in `/etc/openvpn/goabonga-vps/names`, in the format of `/etc/hosts`. They are only useful once a DNS server reads them.
- Empty, a device cannot have a name.
- After a change, the names are written again at the next change of a device.

### `openvpn_reserved_names`

list of str, `[]` by default.

- The full names under `openvpn_domain` that no device can take.

### `openvpn_dns_domain`

str, `""` by default.

- The domain whose names the devices ask to the server, at its address in the VPN. The role does not run this DNS server.
- A device that cannot choose by domain, such as Android, asks it for every name. It must then answer for the Internet too.
- The server restarts when it changes, and the devices connect again.
- Empty, the devices keep their own DNS server.

<!-- END -->

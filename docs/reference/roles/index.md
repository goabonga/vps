# Roles

The roles are in `roles/`. They are shipped as the Ansible collection `goabonga.vps`, and
the playbook `goabonga.vps.site` (`playbooks/site.yml`) applies them to every host, in this
order:

| Role | What it does |
| --- | --- |
| [`version`](version.md) | prints the version that is deployed |
| [`sysctl`](sysctl.md) | sets the parameters of the kernel |
| [`ssh`](ssh.md) | sets the SSH server |
| [`firewall`](firewall.md) | closes the ports of the host |
| [`dns`](dns.md) | answers the DNS questions of the devices of the VPN |
| [`openvpn`](openvpn.md) | runs the VPN |
| [`k3s`](k3s.md) | runs the cluster |
| [`cilium`](cilium.md) | gives the cluster its network |
| [`flux`](flux.md) | makes the cluster apply the repository |

All of them but `version` follow the same rules:

- They do nothing with their default values. An environment turns a role on in
  `inventories/<env>/group_vars/all/<role>.yml`.
- They check every value before they touch the host.
- Turning a role off again leaves the host as it is: a role does not undo what it did.
- They work in check mode, also on a new host.
- A second run changes nothing.

The variables of a role are also shown by Ansible, once the collection is installed:

```sh
scripts/install-collection.sh local
uv run ansible-doc -t role goabonga.vps.ssh
```

# VPN

The VPN gives access to the server: every port of the host at `10.8.0.1`. The traffic to the Internet does
not go through it.

The devices are managed on the server, through SSH. `ssh vpn@<server>` opens a menu, and each command also
works alone:

```sh
ssh vpn@<server> add phone
ssh vpn@<server> show phone > phone.ovpn   # to import in the OpenVPN application
ssh vpn@<server> list
ssh vpn@<server> renew phone               # a new key, the previous one is refused
ssh vpn@<server> remove phone              # cut at once
```

The other devices stay connected whatever the command.

## Give access to someone

1. `add` one name per device, not per person: a lost phone is then removed alone.
2. `show` its profile into a file, and send it by a safe way. **The profile holds the key of the
   device**: delete the file once it is imported.
3. When the person leaves, or the device is lost, `remove` it.

When the VPN does not answer, see its [runbook](../runbooks/vpn.md).

This gives a network access, not a login: SSH still asks for a key, and the API of the cluster for a
certificate.

## Who may manage the devices

The keys of `openvpn_admin_keys`, in `inventories/<env>/group_vars/all/openvpn.yml`. By default they are
the ones of the account that Ansible connects with. The account `vpn` opens nothing but the menu.

## What to keep

The authority of the VPN and its devices are in `/etc/openvpn/goabonga-vps`, on the server only. Without a
[copy](backup.md), a lost server means that every device must be created again.

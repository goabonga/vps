# VPN

The VPN gives access to the server: every port of the host at `10.8.0.1`, and the pages that only answer in the
VPN at `10.8.0.254`. The traffic to the Internet does
not go through it.

The devices are managed on the server, through SSH. `ssh vpn@<server>` opens a menu, and each command also
works alone:

```sh
ssh vpn@<server> add phone
ssh vpn@<server> show phone > phone.ovpn   # to import in the OpenVPN application
ssh vpn@<server> show pc --dnsmasq > pc.ovpn   # for a computer with its own dnsmasq
ssh vpn@<server> list
ssh vpn@<server> renew phone               # a new key, the previous one is refused
ssh vpn@<server> remove phone              # cut at once
```

The other devices stay connected whatever the command.

## The names of the devices

A new device has its own name under `vpn.goabonga.com`, or `vpn.dev.goabonga.com` in development. The other
devices then find it without its address:

```sh
ssh vpn@<server> add laptop                # laptop.vpn.goabonga.com
ssh vpn@<server> add phone camera          # phone.vpn.goabonga.com and camera.vpn.goabonga.com
ssh vpn@<server> add guest --no-dns        # no name
ssh vpn@<server> name laptop files         # one more name
ssh vpn@<server> unname laptop files
ssh vpn@<server> list                      # shows them
```

- **A device that was there before has no name.** `ssh vpn@<server> name <device>` gives it its own one.
- `renew` keeps the names, `remove` takes them away. A change is seen at once, and needs no new profile.
- A name is one word before the domain, and belongs to one device only. When the one of the device is taken,
  or is not a DNS name because it ends with `-`, `add` refuses: choose another one, or add `--no-dns`.
- **A name does not open a device**: its own firewall decides who enters.

## Give access to someone

1. `add` one name per device, not per person: a lost phone is then removed alone.
2. `show` its profile into a file, and send it by a safe way. **The profile holds the key of the
   device**: delete the file once it is imported.
3. When the person leaves, or the device is lost, `remove` it.

When the VPN does not answer, see its [runbook](../runbooks/vpn.md).

This gives a network access, not a login: SSH still asks for a key, and the API of the cluster for a
certificate.

## Open a page of the VPN

Some pages only answer in the VPN, at the address `10.8.0.254`, such as [Grafana](daily.md#open-grafana). The
device finds them by their name, as [what it needs](#what-a-device-needs) says. It only has to trust their
certificate, once.

A computer whose client ignores the DNS of the VPN can have the names in `/etc/hosts`, or in
`C:\Windows\System32\drivers\etc\hosts` on Windows:

```text
10.8.0.254 <name of the page>
```

If a computer has such a line from before, remove it: it would hide a change of the server.

## Trust the pages of the VPN

Their certificates come from the [internal authority](certificates.md#the-internal-authority) of the environment.
A device trusts them once it has its root, `root.crt`. It is public, and is next to the key of the root on the
computer of the owner, in `~/.local/share/goabonga-vps/step-ca/<env>/`.

> **Never send `root.key`**, which is in the same directory.

Give `root.crt` by a way that nobody can change, and compare its fingerprint on the device with the one of the
owner before you install it:

```sh
openssl x509 -in root.crt -noout -fingerprint -sha256
```

| Device | How to install it |
| --- | --- |
| Debian, Ubuntu | `sudo cp root.crt /usr/local/share/ca-certificates/goabonga-vps.crt`, then `sudo update-ca-certificates` |
| Fedora, Arch Linux | `sudo trust anchor root.crt` |
| Chrome on Linux | it has its own list: `certutil -d sql:$HOME/.pki/nssdb -A -t C,, -n goabonga-vps -i root.crt` |
| Firefox on Linux | it has its own list too: Settings, Privacy & Security, View Certificates, Authorities, Import, and trust it for websites |
| macOS | `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain root.crt` |
| Windows | in a terminal of the administrator: `certutil -addstore Root root.crt` |
| Android | Settings, search for "CA certificate", and install the file. Chrome uses it, most other applications do not |
| iOS | open the file, install the profile in Settings, then turn it on in General, About, Certificate Trust Settings |

The tests check the certificate with this root and OpenSSL. The steps of each system are not tested, and the
menus change with the versions.

### What this trust gives

- The cluster holds an intermediate, never the root. It can only sign the names that end with `svc`,
  `svc.cluster.local` or `goabonga.com`, and no address. Who steals it cannot pretend to be another site to
  your device.
- These names include **every** name of `goabonga.com`, the public site too. step-ca refuses to sign the site, but
  who steals the key of the intermediate does not ask step-ca.
- **The root itself has no such limit**: who has its key and its password can sign any name for the devices that
  trust it. This is why it stays offline.
- Each environment has its own root. Only install the one of development on the computer that needs it.

Remove the root from a device that does not need these pages anymore.

## What a device needs

Nothing new: a device keeps its profile. When it connects, the server tells it which DNS to ask,
[its own](../reference/roles/dns.md). What it sends there depends on the client:

| Device | Which questions go to the server |
| --- | --- |
| Android | all of them while the VPN is on |
| iOS, macOS, Windows, with a recent OpenVPN Connect | the ones about our domain |
| Linux, with OpenVPN 2.7 or NetworkManager | the ones about our domain, with `systemd-resolved` |
| Linux, with an older `openvpn` alone | none: it needs a script, such as the one of the package `openvpn-systemd-resolved` |
| Linux, with its own `dnsmasq` | the ones about our domain, with a [profile made for it](#a-computer-with-its-own-dnsmasq) |

The tests check what the server says and answers, with the `openvpn` of Linux. This table comes from the
documentation of the clients and is not tested.

Two settings of a device go around the DNS of the VPN, and our names then do not exist for it:

- the "secure DNS" of a browser, also called DNS over HTTPS;
- on Android, a "Private DNS" with the name of a provider. The automatic choice works.

To check, on a device that is connected:

```sh
nslookup goabonga.com 10.8.0.1   # the server answers
nslookup goabonga.com            # and the device asks it, if the first lines say 10.8.0.1
```

**To go back**, empty `openvpn_dns_domain` in `inventories/<env>/group_vars/all/openvpn.yml`, and deploy. The
devices connect again, and keep their own DNS. A phone that has no Internet anymore only has to leave the VPN.

### A computer with its own dnsmasq

`show <device> --dnsmasq` prints a profile that runs `/usr/bin/openvpn-dnsmasq` when the VPN starts and stops.
This script tells the `dnsmasq` of the computer to send the questions about our domain to the server.

- **The script must be there first**: OpenVPN does not start without it. This repository does not ship it.
- It gets the server and the domain in the variables `foreign_option_<n>`, as `dhcp-option DNS <address>` and
  `dhcp-option DOMAIN <domain>`.
- Only use this profile on such a computer. The device keeps its key: the usual profile still works, but not
  both at the same time.

## Who may manage the devices

The keys of `openvpn_admin_keys`, in `inventories/<env>/group_vars/all/openvpn.yml`. By default they are
the ones of the account that Ansible connects with. The account `vpn` opens nothing but the menu.

## What to keep

The authority of the VPN and its devices are in `/etc/openvpn/goabonga-vps`, on the server only. Without a
[copy](backup.md), a lost server means that every device must be created again.

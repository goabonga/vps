# VPN

**A device is lost or stolen? First, from any computer with the SSH key. It is cut at once:**

```sh
ssh vpn@<server> remove <device>
```

| | |
| --- | --- |
| Identifier | `RB-vpn` |
| Use it when | a device comes, goes, or is lost, or the VPN does not answer |
| Who, access | whoever has a key of `openvpn_admin_keys`: by default the ones of the account `ubuntu` |
| Pipeline | by hand: a profile is a secret, and `ssh vpn@<server>` already is one command |
| Impact | the devices only. The site does not use the VPN, and SSH does not need it |
| Duration | one minute for a device. 10 minutes for a server that does not answer, estimated |
| Last verified | add, renew, remove and the cut at once: `tests/openvpn` |

## Check first

```sh
ssh vpn@<server> list
```

It prints each device, its address, and whether it is connected. `The VPN server does not answer` leads to step 3.

## Steps

1. **Add a device, or give a new key to one**: the commands are in
   [Give access to someone](../operations/vpn.md#give-access-to-someone).
2. **A device is lost**: `remove` it, as above. If it also held an SSH key, or a login to GitHub or OVHcloud, go
   to [Your computer is compromised](compromised-computer.md) too.
3. **Nobody can connect.** [Connect](index.md#connect) through SSH, which does not use the VPN, then:

    ```sh
    sudo systemctl status openvpn-server@goabonga-vps
    sudo journalctl -u openvpn-server@goabonga-vps --since -1h | tail -50
    sudo nft list table inet goabonga_vps | grep 1194         # the firewall must let it in
    sudo systemctl restart openvpn-server@goabonga-vps        # the devices connect again by themselves
    ```

4. **One device cannot connect**: its network may refuse UDP on the port 1194. Try from another one, such as a phone,
   before you change anything. Then `renew` it, and import its new profile.

5. **The names do not answer, or a phone has no Internet while it is connected.** The phone works again as soon as
   it leaves the VPN. On the server:

    ```sh
    sudo systemctl status goabonga-vps-dns
    sudo journalctl -u goabonga-vps-dns --since -1h | tail -50
    sudo systemctl restart goabonga-vps-dns
    resolvectl query goabonga.com    # the other names come from here
    ```

    If only a page of the cluster has no name, look at who publishes it. The first minutes after a start are normal:

    ```sh
    cat /var/lib/goabonga-vps-dns/names/published
    sudo journalctl -u goabonga-vps-dns-webhook -u goabonga-vps-dns-certificate --since -1h | tail -50
    sudo k3s kubectl -n external-dns logs deployment/external-dns --all-containers --tail=50
    ```

    If the server answers but one device does not find our names, look at
    [what this device needs](../operations/vpn.md#what-a-device-needs).

## It worked when

`list` shows the device as `connected`, or does not show it anymore after a `remove`. From the device,
`ping 10.8.0.1` answers.

## Go back

A removed device cannot come back: add it again, under the same name if you like, and import its new profile.

## If it fails

Without the files of `/etc/openvpn/goabonga-vps`, every device must be created again: see
[Backup and recovery](../operations/backup.md#keep-a-copy-of-these).

# Update Ubuntu

**First: what waits, and does the server update itself?** The repository manages neither: no role updates the
packages. [Connect](index.md#connect), then:

```sh
sudo apt-get update && apt list --upgradable
systemctl is-enabled unattended-upgrades; cat /etc/apt/apt.conf.d/20auto-upgrades
ls /var/run/reboot-required 2>/dev/null
```

| | |
| --- | --- |
| Identifier | `RB-update-ubuntu` |
| Use it when | each month, or at once for a serious vulnerability of the kernel, of OpenSSH or of OpenVPN |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: somebody must read what changes, and be there after |
| Impact | a few seconds for the VPN when `openvpn` changes. A [restart](restart-server.md) for a new kernel |
| Duration | 10 minutes, estimated, and the restart |
| Last verified | deduced. Whether `unattended-upgrades` runs in production is not known: write it here once you have looked |

## Check first

Try it in the [development VM](../start/development.md), which comes from the same image:
`scripts/dev-vm.sh ssh sudo apt-get upgrade`, then its restart with `scripts/dev-vm.sh down` and `up`.

## Steps

1. Simulate, and read the names: `sudo apt-get upgrade --simulate | grep ^Inst`
2. Update:

    ```sh
    sudo apt-get upgrade
    ```

    When it asks about a file that was changed, **keep the installed version**: Ansible wrote it.

3. [Restart the server](restart-server.md) if `/var/run/reboot-required` exists.
4. See that the roles find everything in place: `gh workflow run ansible-plan`. It should have nothing to deploy.

## It worked when

`apt list --upgradable` is empty, the [three addresses](site-or-api-down.md) answer, and
`ssh vpn@<server> list` answers.

## Go back

There is no simple way: a package can be put back alone, with `sudo apt-get install <package>=<version>`, if
`apt-cache policy <package>` still lists it. A kernel is chosen at the start, see
[Restart the server](restart-server.md#go-back).

## If it fails

`sudo dpkg --configure -a`, then `sudo apt-get --fix-broken install`. Without SSH:
[SSH access is lost](ssh-lost.md). A new release of Ubuntu is not an update: it is a rebuild of the server, tried in
the VM first.

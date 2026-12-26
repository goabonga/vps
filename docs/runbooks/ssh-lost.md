# SSH access is lost

**First: wait two minutes, then try with only the right key.** A change of SSH or of the firewall that locks
everybody out undoes itself after 120 seconds.

```sh
ssh -v -o IdentitiesOnly=yes -i ~/.ssh/ovh_vps ubuntu@<server>
```

| | |
| --- | --- |
| Identifier | `RB-ssh-lost` |
| Use it when | SSH refuses the key, or does not answer while the site does |
| Who, access | the owner. For the rescue mode: the control panel of OVHcloud, and the mailbox of its technical contact |
| Pipeline | by hand: the pipelines use SSH too |
| Impact | none until the rescue mode, which **stops everything** |
| Duration | 30 to 60 minutes with the rescue mode, estimated |
| Last verified | the return by itself: `tests/ssh` and `tests/firewall`. The rescue mode was never used: its steps come from the [documentation of OVHcloud](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/rescue) |

## Check first

| You get | It means |
| --- | --- |
| `Permission denied (publickey)` | the server does not know this key: the wrong one, or it was removed. Look for a copy of `~/.ssh/ovh_vps` in your safe place |
| `Too many authentication failures` | your agent offered other keys first: use the command above |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | **stop.** Did you reinstall the server? If not, somebody may be in the middle: compare the fingerprint with the one of the screen (KVM) of the control panel |
| a timeout, and the site answers | the port 22 is closed, for you or for all. Try from another network, then through the VPN: `ssh -i ~/.ssh/ovh_vps ubuntu@10.8.0.1` |
| a timeout, and the site does not answer | [The site or the api does not answer](site-or-api-down.md) |

## Steps

When neither another copy of the key nor the VPN works, change the files from outside.

### Rescue mode

1. Warn the users: everything stops. In the control panel of OVHcloud, on the page of the server, choose
   *Reboot in rescue mode*. The temporary password comes by email.
2. Connect. The rescue system has another host key, so keep it apart:

    ```sh
    ssh -o UserKnownHostsFile=~/.ssh/known_hosts_rescue root@<server>
    lsblk                      # the disk of 75 GB is yours, often sdb: its big partition is the system
    mount /dev/sdb1 /mnt && ls /mnt/home/ubuntu
    ```

3. Repair only what is broken:

    ```sh
    # The key is lost: add the public half of a new one.
    echo '<the content of the new .pub file>' >> /mnt/home/ubuntu/.ssh/authorized_keys
    # The settings of SSH are wrong: remove the file that Ansible wrote.
    mv /mnt/etc/ssh/sshd_config.d/00-goabonga-vps.conf /mnt/root/
    # The firewall is wrong: the server starts without it, and with every port open.
    mv /mnt/etc/goabonga-vps-firewall.nft /mnt/root/
    ```

4. `umount /mnt`, then choose *Reboot my VPS* in the control panel, without the rescue mode.

## It worked when

The first command of this page opens a shell, and [the site answers](site-or-api-down.md).

## Go back

- After the repair, start `gh workflow run ansible-plan`: its deployment writes again the files that you moved.
  Correct their cause on `main` first. **Do it the same day if you removed the firewall.**
- A new key must reach the pipelines too: [Rotate the SSH key](rotate-ssh-key.md), from step 2.

## If it fails

The disk does not mount, or is damaged: open the [PRA](../continuity/disaster-recovery.md#1-the-server-is-lost).

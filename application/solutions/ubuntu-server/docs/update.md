# Update the solution

## From one version to the next

1. Read the changelog: it says what changes on your server.
2. Unzip the new version **beside** the old one.
3. Copy your inventory:

   ```sh
   cp ubuntu-server-1.0.0/inventory/hosts.yml ubuntu-server-1.1.0/inventory/
   ```

4. Look, then apply:

   ```sh
   ansible-playbook harden.yml --check --diff
   ansible-playbook harden.yml
   ```

## The numbers

- The first one changes when you must do something yourself.
- The second one, when the solution does more.
- The third one, for a correction.

## Going back

Run `harden.yml` from the old version again: it puts its own settings back.

## Removing everything

```sh
sudo systemctl disable --now harden-firewall.service
sudo rm /etc/systemd/system/harden-firewall.service /etc/nftables.d/harden.nft
sudo rm /etc/ssh/sshd_config.d/00-harden.conf /etc/sysctl.d/90-harden.conf
sudo rm /etc/apt/apt.conf.d/90-harden
sudo systemctl daemon-reload
sudo systemctl reload ssh.service
```

The settings of the kernel go away at the next reboot.

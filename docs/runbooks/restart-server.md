# Restart the server

**First: is a deployment running? `gh run list --status in_progress --limit 5`. Wait for its end.**

| | |
| --- | --- |
| Identifier | `RB-restart-server` |
| Use it when | an update of the kernel needs it, or the server does not answer anymore |
| Who, access | the owner, with SSH on the server, or the control panel of OVHcloud |
| Pipeline | by hand: somebody must be there if the server does not come back |
| Impact | everything stops: the site, the api, the VPN |
| Duration | **not measured**. Estimated: 5 to 10 minutes until the site answers. Write the real one in the [sheet](../continuity/exercises.md) |
| Last verified | never as a whole. Tested one by one: the pods keep their data, OpenBao unlocks by itself. The services k3s, OpenVPN and the firewall start at boot, deduced from the roles |

## Check first

[Connect](index.md#connect), then make sure that all is well before, to know what is new after:

```sh
kubectl get pods --all-namespaces | grep -v -E 'Running|Completed'
kubectl get certificates --all-namespaces
df -h /
```

[Warn the users](../continuity/business-continuity.md#warn-the-users) of a planned restart.

## Steps

1. Restart:

    ```sh
    date; sudo systemctl reboot
    ```

    When SSH does not answer: *Reboot my VPS* in the control panel.

2. Wait for SSH, then look at the system:

    ```sh
    uptime
    systemctl --failed
    systemctl is-active k3s openvpn-server@goabonga-vps goabonga-vps-firewall
    ```

3. Look at the cluster until nothing is left in the list. The order of the starts is random: some pods restart a
   few times.

    ```sh
    kubectl get pods --all-namespaces | grep -v -E 'Running|Completed'
    ```

## It worked when

- `systemctl is-active` printed `active` three times.
- The [three addresses](site-or-api-down.md) answer 200, and `ssh vpn@<server> list` answers.
- The password of Grafana is a new one: this is expected.

## Go back

The previous kernel can be chosen in the menu of the start, on the screen (KVM) of the control panel.

## If it fails

After 15 minutes without SSH, look at the screen (KVM), then use the [rescue mode](ssh-lost.md#rescue-mode).
SSH answers but not the site: [The site or the api does not answer](site-or-api-down.md).

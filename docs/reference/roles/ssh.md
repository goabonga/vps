# ssh

Sets the SSH server with one file, `/etc/ssh/sshd_config.d/00-goabonga-vps.conf`. sshd keeps
the first value that it reads for a setting, so this file wins over the ones of the image.

Both environments accept keys only, refuse root, and close a connection after 3 failed keys.

> If your SSH agent holds many keys, the server may refuse you before the right one is tried.
> Give only this key: `ssh -o IdentitiesOnly=yes -i <key> ubuntu@<server>`.

## A change cannot lock you out

A bad setting could close the door to Ansible itself. So the host protects itself:

```mermaid
sequenceDiagram
  participant A as Ansible
  participant H as Host
  A->>H: plan the return to the previous settings, in 120 seconds
  A->>H: write the new settings and reload sshd
  A->>H: open a new connection
  alt the new connection works
    A->>H: cancel the return
  else it does not
    H->>H: put the previous settings back
  end
```

The role then checks that the server really uses the values, with `sshd -T`.

## Variables

<!-- BEGIN role ssh -->

### `ssh_settings`

dict, `{}` by default.

- The settings, as a mapping from an sshd_config keyword to its value. A boolean is written `yes` or `no`.
- Emptying it leaves the file of a previous run in place.
- `Include`, `Match`, `Port`, `ListenAddress`, `AddressFamily` and `PubkeyAuthentication` are refused.
- The values are compared with the ones that `sshd -T` prints. Write them the same way, such as 30 rather than `30s`.

### `ssh_rollback_delay`

int, `120` by default.

- How long the host waits, in seconds, before it puts the previous settings back by itself.

<!-- END -->

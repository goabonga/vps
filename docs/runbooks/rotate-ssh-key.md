# Rotate the SSH key

**First: add, check, and only then remove. Keep a shell open on the server until the end.**

| | |
| --- | --- |
| Identifier | `RB-rotate-ssh-key` |
| Use it when | the key leaked, a computer is lost, or once a year |
| Who, access | the owner, with the current key and GitHub. Without any key: [SSH access is lost](ssh-lost.md) |
| Pipeline | by hand: a pipeline would replace the key that it uses |
| Impact | none. The pipelines cannot reach the server between a bad change and its repair |
| Duration | 20 minutes, estimated |
| Last verified | deduced from the roles and the workflows |

## Check first

[Connect](index.md#connect), leave this shell open, and look at the keys that are accepted:
`cat ~/.ssh/authorized_keys`.

## Steps

1. Make the new one on your computer, with a passphrase for you, and add it to the server:

    ```sh
    ssh-keygen -t ed25519 -C "ovh-vps" -f ~/.ssh/ovh_vps.new
    ssh-copy-id -f -i ~/.ssh/ovh_vps.new.pub -o IdentityFile=~/.ssh/ovh_vps ubuntu@<server>
    ssh -o IdentitiesOnly=yes -i ~/.ssh/ovh_vps.new ubuntu@<server> hostname
    ```

2. Give a key to the pipelines. They cannot type a passphrase: make another one without, `ovh_vps.ci`, in the same way,
   and add it to the server too. Then write it in the four environments:

    ```sh
    for environment in ansible-production-plan ansible-production-apply kubernetes-production-apply runbooks-production; do
      gh secret set VPS_SSH_KEY --env "$environment" < ~/.ssh/ovh_vps.ci
    done
    ```

3. Check it with a plan, which changes nothing: `gh workflow run ansible-plan`. Its success proves only the first
   environment.
4. Remove the old line of `~/.ssh/authorized_keys` on the server, then rename the new files on your computer.
   [Copy them](../operations/local-secrets.md) to your safe place.
5. The menu of the VPN copies the keys of `ubuntu` at each deployment of Ansible. The plan of step 3, started again,
   shows it: deploy it.

## It worked when

The old key is refused, by SSH **and** by the menu of the VPN:
`ssh -o IdentitiesOnly=yes -i <old key> vpn@<server> list`.

## Go back

Until step 4, the old key still works everywhere.

## If it fails

The shell that you kept open can write `authorized_keys` again. Without it: [SSH access is lost](ssh-lost.md).

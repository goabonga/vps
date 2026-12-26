# OpenBao is sealed or lost

**First: breathe. No application uses OpenBao today, so the visitors see nothing. What must not be lost is
`seal.key`, on the computer of the owner.**

| | |
| --- | --- |
| Identifier | `RB-openbao` |
| Use it when | `openbao-0` is not ready, `bao status` says `Sealed true`, or `external-secrets` cannot read a secret |
| Who, access | the owner, with SSH on the server, **and** the directory `~/.local/share/goabonga-vps/openbao/production/` |
| Pipeline | [`restart`](../operations/run-a-runbook.md) of `openbao` for step 3. The rest by hand: `seal.key` never goes to GitHub |
| Impact | none today. Later: a secret that already is in the cluster stays, a new value does not arrive |
| Duration | 10 minutes, estimated |
| Last verified | that it unlocks by itself after a restart and keeps its data: `tests/openbao`. That a copy brings back a lost volume: `tests/openbao-backup`. The rest is deduced |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n openbao get pods,certificates,persistentvolumeclaims
kubectl -n openbao get secret openbao-seal
kubectl -n openbao exec openbao-0 -c openbao -- bao status
kubectl -n openbao logs openbao-0 -c openbao --tail=50
```

## Steps

1. The certificate is not ready: [A certificate is not renewed](alert-certificate-not-renewed.md).
2. The Secret `openbao-seal` is not found: put the key back from your computer. The pod then starts by itself.

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/openbao.py init production
    ```

    `the key of the cluster is not the one of ...` means that this directory is not the right one: look for the
    copy, and change nothing.

3. The Secret is there, but OpenBao stays sealed: restart it.

    ```sh
    kubectl -n openbao delete pod openbao-0
    kubectl -n openbao get pods --watch              # until it is ready, then Ctrl-C
    ```

4. Its volume is lost, and OpenBao starts empty. **With a
   [copy](../operations/backup.md#restore-openbao)**, restore it. The old recovery key comes back with it, so do not
   move `recovery.key`:

    ```sh
    scripts/backup.py restore production openbao --dry-run
    scripts/backup.py restore production openbao --replace
    ```

    **Without a copy**, the new recovery key is not the old one: move the old one away, then call the script, which makes
    another.

    ```sh
    cd ~/.local/share/goabonga-vps/openbao/production && mv recovery.key "recovery.key.$(date +%F)"
    cd - && scripts/openbao.py init production
    ```

    Then write each secret again with `scripts/openbao.py put <namespace>/<service> <name>`. The list is in
    `kubernetes/components/openbao/config/applications`. The key of the accounts cannot be written again, nobody has it:
    `scripts/openbao.py make auth/auth encryption-keys` makes another, and
    [what the first one encrypted is lost](../operations/accounts.md#what-is-lost-with-what).

## It worked when

`bao status` shows `Sealed false`, and `scripts/openbao.py init production` says "OpenBao has all its keys".

## Go back

The old `recovery.key` keeps its date in its name: put it back if the old data comes back.

## If it fails

Without `seal.key`, neither the data nor a copy of them can be read, by anybody: the copies do not replace this key.
Start again with a new key, as in [Rotate the seal key](rotate-seal-key.md), and ask the providers of each secret for a new one.

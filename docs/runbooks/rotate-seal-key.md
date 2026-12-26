# Rotate the seal key

**First: are there secrets in OpenBao? If the list of
`kubernetes/components/openbao/config/applications` is empty, as today, start again from nothing: this page. If it is
not, stop: a rotation is not possible today.**

| | |
| --- | --- |
| Identifier | `RB-rotate-seal-key` |
| Use it when | `seal.key` leaked, or a computer that holds it is lost |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: `seal.key` never goes to GitHub, and the data are deleted |
| Impact | none while no application uses OpenBao. **It deletes what OpenBao holds** |
| Duration | 15 minutes, estimated |
| Last verified | never. That the script makes the keys once: `tests/openbao` |

Whoever has `seal.key` **and** a copy of the data can read them. The key alone opens nothing.

## Check first

[Connect](index.md#connect), then `kubectl -n openbao get pods,persistentvolumeclaims`. The volume must be
`data-openbao-0`, and nothing else.

## Steps

1. On your computer, move the old keys away:

    ```sh
    mv ~/.local/share/goabonga-vps/openbao/production ~/.local/share/goabonga-vps/openbao/production.old
    ```

2. On the server, remove the old key and the data. OpenBao then stays stopped until step 3: Flux does not
   put back what was changed by hand (deduced). Deploy nothing meanwhile.

    ```sh
    kubectl -n openbao delete secret openbao-seal
    kubectl -n openbao scale statefulset/openbao --replicas=0
    kubectl -n openbao delete persistentvolumeclaim data-openbao-0
    ```

3. On your computer, make the new key, then start OpenBao:

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/openbao.py init production
    $KUBECTL -n openbao scale statefulset/openbao --replicas=1       # with zsh: ${=KUBECTL}
    ```

4. Once `openbao-0` is ready, call `scripts/openbao.py init production` again: it makes the recovery key.
5. [Copy both keys](../operations/local-secrets.md) to your safe place, and delete `production.old` everywhere.

### Once OpenBao holds secrets

**Not possible today.** OpenBao can change its key and keep its data, with `previous_key` and `current_key` in the
section `seal "static"` of its [configuration](https://openbao.org/docs/configuration/seal/static/). But
`config/server.hcl` and `scripts/openbao.py` only know one key, named `1`. This must be written and tested before the
first secret of an application.

## It worked when

`scripts/openbao.py init production` says "OpenBao has all its keys", and `openbao-0` is ready.

## Go back

After step 2, the data are gone. Before it, move the directory back.

## If it fails

[OpenBao is sealed or lost](openbao.md).

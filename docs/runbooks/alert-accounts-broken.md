# The accounts refuse people because of a setting

**First: what was changed last? This never comes from who signs in.**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-broken` |
| Use it when | the alert `AccountsBroken` is on: the accounts met `unreadable` or `no-address` in the last 15 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | with `no-address`, nobody can sign in. With `unreadable`, it depends on what cannot be read: the key that signs the tokens stops every sign-in, an authenticator stops one person |
| Duration | 10 to 60 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth logs deployment/auth -c auth --since=1h | grep -E 'unreadable|no-address'
kubectl -n auth get externalsecret auth-keys
```

## Steps

1. `no-address`: a request came without the address of who calls. Something calls the accounts without the gateway,
   or the last update of Cilium changed what it adds. [Go back](go-back.md) to the previous version.
2. `unreadable`: `what` in the log says what cannot be read. It was encrypted with a key that `encryption-keys` does
   not hold any more. Somebody wrote over it: list its versions, which OpenBao keeps:

    ```sh
    kubectl -n openbao exec openbao-0 -c configure -- sh -c \
      'export BAO_TOKEN=$(bao login -method=cert -token-only name=admin); bao kv metadata get kv/auth/auth/encryption-keys'
    ```

3. OpenBao keeps the first key, but its pod may not read it, on purpose: no command of the repository gets a previous
   version back. [Restore OpenBao](../operations/backup.md#restore-openbao) from a copy of before the write. External
   Secrets then copies the key within 5 minutes. Restart the accounts:

    ```sh
    kubectl -n auth delete pod --selector=app.kubernetes.io/name=vps-auth
    ```

   Without a copy from before the write, go to [If it fails](#if-it-fails).

## It worked when

No new line in the log for 15 minutes, then the alert goes away. Sign in yourself, with your second factor.

## Go back

Nothing to undo. What was encrypted meanwhile with the other key is lost for the same people.

## If it fails

The first key is lost. The people keep their account and their password. `replace-keys` makes a new key to sign, and
`reset-factors <email>` lets a person add an authenticator again: both are commands of
[the administrator](../operations/accounts.md#the-commands).

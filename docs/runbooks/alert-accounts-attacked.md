# Somebody attacks the accounts

**First: the limits are tighter already, and no account is locked. Look for a sign-in that succeeded.**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-attacked` |
| Use it when | the alert `AccountsAttacked` is on: the signs `password-known`, `list-tried`, `wrong-sign-ins` or `tokens-reused` last for a minute |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | who was never here before has fewer tries. The others see nothing |
| Duration | 15 to 60 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth logs deployment/auth -c auth --since=2h | grep attack-
```

The field `detail` is the sign. The console shows the account, or the first address, on its page of the log.

## Steps

1. Do what [the table of the signs](../operations/accounts-attacks.md#what-to-look-at) says for this one.
2. Look at the lines `sign-in` of the same time, in the log of the console. For an account that somebody else
   entered, close it, then reach the person in another way than by email:

    ```sh
    kubectl -n auth exec deployment/auth -c auth -- /usr/bin/python3 -m vps_auth.admin disable <email>
    ```

3. An account of an administrator was entered: treat it as [the server](compromised-server.md), since it decides who
   signs in to what.

## It worked when

the log has a line `attack-ended` for this sign, and the alert goes away.

## Go back

`enable <email>` opens the account again, with the same command. Its sessions stay ended.

## If it fails

Somebody signed in to many accounts: `replace-keys --end-everything` ends every session and every token of everybody. All sign in again. Not verified in production.

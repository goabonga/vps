# The accounts cannot send an email

**First: were the settings changed? Somebody may wait for a link now.**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-email-failing` |
| Use it when | the alert `AccountsEmailFailing` is on: an email of the accounts was not sent in the last 15 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | no sign-up, no new password by email, and no warning to who is attacked. Who has a password signs in |
| Duration | 10 to 20 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth logs deployment/auth -c auth --since=1h | grep mail-failed
```

The field `why` has the reason, without the address nor the password.

## Steps

1. Look at [what the mail server says](alert-email-failing.md#steps): the causes are the same as for the alerts, which
   have their own settings.
2. Give all the settings again, from the root of the repository. The accounts restart, for less than a minute:

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/accounts-email.py set
    ```

3. After a new password, revoke the old one at the provider.

## It worked when

you ask for a new password on the page of the sign-in, and the email arrives.

## Go back

Call `set` again with the previous settings.

## If it fails

An invitation needs no email: the command `invite` prints its link. Use another account or another provider for the rest.

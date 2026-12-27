# The accounts cannot send an email

**First: were the settings changed? Somebody may wait for a link now. The emails wait too, and leave once it is
corrected.**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-email-failing` |
| Use it when | the alert `AccountsEmailFailing` is on: in the last 15 minutes, an email of the accounts failed for the third time, about 3 minutes after the first try, or was given up |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | no sign-up, no new password by email, and the warnings are late. Who has a password signs in. An email with a link is given up after an hour, an invitation after a day, a warning after 3 days |
| Duration | 10 to 20 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth logs deployment/auth -c auth --since=1h | grep -E 'mail-(delayed|late|failed)'
```

The field `why` has the reason, without the address nor the password. `mail-delayed` is a try that failed,
`mail-late` the third one of an email, and `mail-failed` an email that is given up. With `Full`, too many of them wait.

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

you ask for a new password on the page of the sign-in, and the email arrives. What waited leaves within an hour, without
anything to do. Who asked for a link more than an hour ago asks again.

## Go back

Call `set` again with the previous settings.

## If it fails

An invitation needs no email: the command `invite` prints its link. Use another account or another provider for the rest.

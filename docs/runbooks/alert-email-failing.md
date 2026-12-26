# The emails are refused

**First: look at the other alerts. You did not receive them.**

| | |
| --- | --- |
| Identifier | `RB-alert-email-failing` |
| Use it when | the alert `EmailFailing` is on: the mail server refuses the emails of the alerts, or does not answer, for 10 minutes |
| Who, access | the owner, with SSH on the server, and the account that sends the emails |
| Pipeline | by hand: the mail server, the addresses and the password never go to GitHub |
| Impact | none for the visitors. The alerts are only seen in Prometheus and in Grafana |
| Duration | 10 to 20 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then see what is wrong besides this, with the
[alerts](../operations/daily.md#look-at-the-alerts), and read why the emails do not leave:

```sh
kubectl -n monitoring logs deployment/alertmanager --tail=200 | grep -i notify
```

This log may show the addresses: do not copy it in an issue.

## Steps

1. Find the cause in the log. [Alerts by email](../operations/alerts.md#when-no-email-arrives) has what the test says:

    | What it says | What to do |
    | --- | --- |
    | a password or a user that is refused | make a new password for this use at the provider, then step 2 |
    | a sender or a recipient that is refused | use the address that the provider lets this account send from, then step 2 |
    | a certificate that is not valid | check the name of the mail server, then step 2. **Do not look for a way around it**: the password would go to somebody else |
    | no answer, or a timeout | see whether the provider announces an incident. If not, check the name and the port, 465 or 587, then step 2 |
    | too many emails | wait. Alertmanager tries again |

2. Give all the settings again, from the root of the repository, and try them:

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/alert-email.py set
    scripts/alert-email.py test
    ```

3. After a new password, revoke the old one at the provider.

## It worked when

The test arrives in your mailbox, and the alert goes away after about 10 minutes without a refusal.

## Go back

Call `set` again with the previous settings.

## If it fails

Use another account or another provider. Until it works, look at the alerts yourself, at least once a day.

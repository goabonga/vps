# No mail server is set

**First: nothing is broken. No alert can reach you by email: until this is done, look at the alerts yourself.**

| | |
| --- | --- |
| Identifier | `RB-alert-email-off` |
| Use it when | the alert `EmailOff` is on: Alertmanager runs without the settings of the emails, or refused them |
| Who, access | the owner, with SSH on the server, and an account that may send emails |
| Pipeline | by hand: the mail server, the addresses and the password never go to GitHub |
| Impact | none for the visitors. The alerts are only seen in Prometheus and in Grafana |
| Duration | 15 minutes, estimated, with the account at hand |
| Last verified | that the alert starts: `tests/prometheus`. That the settings are taken, and that wrong ones send nothing: `tests/alertmanager`. Never with a real provider |

## Check first

[Connect](index.md#connect), then see whether the settings were ever given:

```sh
kubectl -n monitoring get externalsecret alertmanager-email
kubectl -n monitoring logs deployment/alertmanager | grep -i 'not valid'
```

- `READY` is not `True`: they were never given, or OpenBao does not answer.
- `the settings of the emails are not valid`: they arrived, and Alertmanager refused them.

## Steps

1. OpenBao must be ready, or nothing can be given. If it is not, follow [OpenBao is sealed or lost](openbao.md):

    ```sh
    kubectl -n openbao get pods
    ```

2. Give the settings, from the root of the repository. They are asked for, and never shown. See
   [what to ask your provider](../operations/alerts.md#turn-the-emails-on):

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/alert-email.py set
    ```

3. Try them, which takes up to 6 minutes:

    ```sh
    scripts/alert-email.py test
    ```

## It worked when

The test arrives in your mailbox, then its end. The alert goes away within a few minutes.

## Go back

Call `set` again with other settings. The previous ones are not kept: they are at your provider.

## If it fails

The mail server refuses the test: [The emails are refused](alert-email-failing.md). Until it works, make the
[weekly checks](regular-checks.md#each-week) more often.

# Alerts by email

Prometheus watches [some rules](../reference/components/prometheus.md#alerts), and
[Alertmanager](../reference/components/alertmanager.md) sends what they find to one address. **No email is sent
until you give a mail server.**

> A server that is down cannot send an email. See [what watches the server](#what-watches-the-server-itself).

## Turn the emails on

1. Get from your email provider, for an account that may send emails with a program:
    - the name of its server for sending (SMTP), and its port: 587 (STARTTLS) or 465 (TLS). No other port is open;
    - the user, often the address itself;
    - a password or a token made for this use only, which can be revoked alone. Do not use the password of your
      mailbox;
    - the address that it may send from. Most providers refuse any other one. It may be the user, and the
      recipient may be in the same account.

2. Give them to the cluster. They are asked for, never shown, and kept in OpenBao only:

    ```sh
    export KUBECTL="ssh ubuntu@<server> sudo k3s kubectl"
    scripts/alert-email.py set
    ```

3. Try them. It takes up to 6 minutes, and says whether the mail server took the email:

    ```sh
    scripts/alert-email.py test
    ```

    Two emails arrive: the test, then its end. Look in the spam too, and tell your mailbox that they are not.

To change something, call `set` again: it asks for everything. After a new password, revoke the old one at your
provider.

A password manager can give the settings instead of you, as JSON on the standard input:

```sh
<command of the password manager> | scripts/alert-email.py set
```

The keys are `host`, `port`, `from`, `to`, `username` and `password`.

## When no email arrives

| What you see | Cause | What to do |
| --- | --- | --- |
| "the emails are off" | the settings are missing, or not valid | `scripts/alert-email.py set` |
| "the email was refused" | the password, the sender or the certificate | read the log below, then `set` again |
| "the mail server does not answer" | a wrong name or port | same |
| "took the email", and nothing arrives | the provider dropped it | the spam, then the sent emails of the account |
| "Prometheus has no measure of Alertmanager" | the monitoring does not run | [what is not ready](daily.md#is-everything-deployed) |

The log says why. It may show the addresses: do not copy it in an issue.

```sh
kubectl -n monitoring logs deployment/alertmanager | grep -i notify
```

Three alerts watch the emails themselves: `EmailOff`, `EmailFailing` and `AlertmanagerUnreachable`. When they are
true, no email can say it. [Look at them](daily.md#look-at-the-alerts) in Prometheus or in Grafana.

The port 25 is not used: it is for mail servers that talk to each other, without a password, and hosting providers
often close it against spam.

## Silence an alert

During some work, for instance:

```sh
kubectl -n monitoring exec deployment/alertmanager -- amtool \
  --alertmanager.url=https://localhost:9093 --http.config.file=/config/client.yaml \
  silence add alertname=DiskAlmostFull --duration=2h --author=owner --comment=work
```

`silence query` lists them, and `silence expire <id>` ends one. A new pod forgets them. Not verified.

## What watches the server itself

**Nothing.** Everything above runs on the server: when it is down or cut from the Internet, no email is sent, and
this silence looks like good news. Only something that runs elsewhere can say it. There are two ways, and none is
chosen:

- **It calls the server**: a service elsewhere asks for the public page every few minutes, and writes to you when it
  does not answer. It needs an account there, and nothing here. It sees neither the monitoring nor the emails.
- **The server calls it** (a "dead man's switch"): an alert that is always on makes Alertmanager call an address every
  few minutes, and the service writes to you when the calls stop. This also proves that Prometheus and
  Alertmanager work. It needs an account there, its address in OpenBao, since whoever has it can fake the calls, a
  receiver in the settings of Alertmanager, and the port 443 open to this service in its network policy.

Either one must write to you without using this server, nor a mailbox that depends on it.

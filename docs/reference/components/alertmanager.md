# alertmanager

Sends the alerts of Prometheus to the owner by email, once the owner has given a mail server.

<!-- BEGIN component alertmanager -->

|  |  |
| --- | --- |
| Runs | alertmanager `v0.35.1` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md), [`external-secrets`](external-secrets.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/certificate.yaml), [`config/alerts.html.tmpl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/alerts.html.tmpl), [`config/client.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/client.yaml), [`config/messages.tmpl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/messages.tmpl), [`config/off.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/off.yaml), [`config/settings.sh`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/settings.sh), [`config/web.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/config/web.yaml), [`deployment.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/deployment.yaml), [`emails/alerts.mjml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/emails/alerts.mjml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/policies.yaml), [`secret.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alertmanager/secret.yaml) |

<!-- END -->

[prometheus](prometheus.md) decides what is wrong, and Alertmanager decides what to say, and when. See
[Alerts by email](../../operations/alerts.md) to turn the emails on.

- **It runs without any setting.** The alerts then go nowhere, and the alert `EmailOff` says so in Prometheus
  and in Grafana. Nothing else waits for the settings.
- **The mail server, the addresses and the password are secret**: the repository is public. They come from
  [openbao](openbao.md) through [external-secrets](external-secrets.md), and are read within 8 minutes when they
  change, without a restart. Settings that are not valid turn the emails off, and the log says it.
- **Nothing is sent without TLS**, to a server whose certificate is not the right one, nor to another port than
  465 (TLS from the start) and 587 (STARTTLS).
- It only answers to the certificates of alloy, of Prometheus and its own. It cannot tell them apart: each could
  add an alert or silence one. **Its pages are open to nobody**, since they ask for a certificate too: silences
  are made [with a command](../../operations/alerts.md#silence-an-alert).
- Its network policy cannot name the mail server, which is secret. It opens the ports 465 and 587 of any address
  out of the cluster, and the DNS.
- It keeps on its disk what it sent and the silences, for as long as its pod lives. A new pod says once more what
  is still wrong.

## What it sends

| Rule | Value |
| --- | --- |
| One email for each kind of alert | with every object that has it |
| Waits before the first email | 30 seconds, to group what comes together |
| Says what is new, or over | 5 minutes after the previous email of the same kind, at the earliest |
| Says it again while it lasts | every 4 hours when it is critical, every day when it is a warning |
| Keeps quiet | about everything else while nothing is measured: `MeasuresMissing` says it |

Each email is one message with a plain text and an HTML version, which say the same: the program that reads it chooses.
The HTML loads nothing from elsewhere, and says the severity in words. It is made from `emails/alerts.mjml` by
`scripts/emails.py`: change this file, never `config/alerts.html.tmpl`, and change the text in
`config/messages.tmpl` too.

An email has the summary of the alert, with its value, its name, its severity and its times. It also has a link to
its [runbook](../../runbooks/index.md#which-alert-is-it) on GitHub, which opens when the server does not. The rule gives it,
in the annotation `runbook_url`.

> "Over" may also mean "not measured anymore": when the measures stop, an alert ends after 5 minutes, and
> `MeasuresMissing` follows.

## Why not Grafana

Grafana could send emails too. It keeps nothing here: with each new pod it would forget its silences and what it
sent. The rules would have to move there from Prometheus, and it would need more memory. Alertmanager only does
this, with the rules that exist.

Not in mutual TLS: the kubelet only checks that the port is open, and the mail server asks for a password.

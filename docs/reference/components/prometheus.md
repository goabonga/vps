# prometheus

The measures and the alert rules, with kube-state-metrics for the state of Flux.

<!-- BEGIN component prometheus -->

|  |  |
| --- | --- |
| Runs | kube-state-metrics `v2.21.0`, prometheus `v3.17.0-distroless` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it is removed |
| Files | [`certificates.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/certificates.yaml), [`files/flux.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/flux.yaml), [`files/kube-state-metrics-web.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/kube-state-metrics-web.yaml), [`files/probe.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/probe.yaml), [`files/prometheus.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/prometheus.yaml), [`files/rules.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/rules.yaml), [`files/web.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/files/web.yaml), [`kube-state-metrics.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/kube-state-metrics.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/policies.yaml), [`prometheus.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/prometheus/prometheus.yaml) |

<!-- END -->

Prometheus stores the measures, answers questions about them and watches the rules of
`components/prometheus/files/rules.yaml`. **It scrapes nothing**: [alloy](alloy.md) collects every
measure and writes them to it.

- It keeps 15 days of measures, or 2 GB: the first limit that is reached counts.
- It only answers to a certificate with the name of alloy, of grafana, or its own. Alloy and
  Grafana may both read and write: Prometheus cannot tell the two apart.
- kube-state-metrics says whether each object of Flux is ready and when the scheduled jobs succeeded, and
  nothing else. It only answers to alloy.

## Alerts

[alertmanager](alertmanager.md) sends them by email, once a mail server is set. They are also seen in Prometheus and
in Grafana. Each one has its [runbook](../../runbooks/index.md#which-alert-is-it).

| Alert | When |
| --- | --- |
| `MeasuresMissing` | nothing measures the server for 10 minutes |
| `DiskAlmostFull` | less than 15% of a disk is left for 15 minutes |
| `MemoryAlmostFull` | less than 10% of the memory is left for 10 minutes |
| `CertificateNotRenewed` | a certificate should have been renewed two hours ago |
| `FluxNotReady` | an object of Flux is not ready for 20 minutes |
| `BackupTooOld` | the last copy of a backup that is turned on was made more than 12 minutes ago |
| `BackupFailed` | a copy failed, after two tries |
| `BackupSlow` | a copy takes more than a minute, for 15 minutes |
| `BackupLarge` | a copy is bigger than 100 MiB, for 15 minutes |
| `AccountsDown` | nothing measures the accounts for 5 minutes |
| `AccountsAttacked` | somebody guesses many accounts, has a password, or uses a token twice, for a minute |
| `AccountsStrained` | another sign of an attack lasts, or who signed in before finds no place, for 5 minutes |
| `AccountsBroken` | the accounts cannot read what they encrypted, or do not know who calls |
| `AccountsEmailFailing` | an email of the accounts is late, or was given up |
| `AlertmanagerUnreachable` | the alerts do not reach Alertmanager for 10 minutes |
| `EmailFailing` | emails are refused, or the mail server does not answer, for 10 minutes |
| `EmailOff` | no mail server is set for 10 minutes |

No email can say the last three while they are true.

Not in mutual TLS: the kubelet only checks that a port is open, and kube-state-metrics shows its
token to the API of Kubernetes.

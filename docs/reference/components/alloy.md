# alloy

Collects the logs and the measures of the server and of every service.

<!-- BEGIN component alloy -->

|  |  |
| --- | --- |
| Runs | alloy `v1.23.0` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md), [`prometheus`](prometheus.md), [`loki`](loki.md) |
| When its files go away | it is removed |
| Files | [`alloy.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/alloy.yaml), [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/certificate.yaml), [`files/config.alloy`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/files/config.alloy), [`journal.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/journal.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/policies.yaml), [`rights.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/alloy/rights.yaml) |

<!-- END -->

One Alloy collects everything. It sends the logs to [loki](loki.md) and the measures to
[prometheus](prometheus.md), with the certificate of `alloy.monitoring.svc`. It tells nothing to its
vendor.

It runs without root nor any privilege. What it can read:

| What | How | Why |
| --- | --- | --- |
| `/var/log/journal` of the server, read-only | a volume, with the group `adm` | the logs of the system and of k3s |
| the logs of every pod | the API of Kubernetes | their files can only be read by root |
| the list of the pods and of the services | the API of Kubernetes | to find what to collect |
| the measures of the kubelet and of the containers | the kubelet, port 10250 | memory, processor and network of each container |
| the measures of PostgreSQL and of the DNS | the port of their pod | whether they answer, and how fast |
| the processor, the memory and the disk of the server | `/proc` and `/sys` of its own container | they show the whole server |

> **Alloy reads the logs of every pod**: a service must never write a secret in its logs.

- `files/config.alloy` only keeps the series that a dashboard or an alert can use. A measure of a
  known program that is missing must be added to its list there.
- One kind of line is left out: `error on TLS handshake from <address>: EOF`, of the containers
  named `mtls*`. The kubelet causes it every ten seconds, when it checks that the port of a
  ghostunnel is open. The line of a refused certificate stays.
- Nothing is lost while Loki or Prometheus is away. The logs wait in their files, and the measures
  on the volume of Alloy, for about two hours. Only the last lines can be lost, when Alloy stops
  while Loki is away too.
- Ubuntu makes `/var/log/journal` when it is installed. If a server does not have it, Kubernetes
  makes it empty, and the logs of the system arrive once the server has restarted.

Not in mutual TLS: the API of Kubernetes and the kubelet, to which Alloy shows a token; Flux,
Cilium, PostgreSQL, the DNS of the cluster and the programs of cert-manager, which serve their
measures in clear and cannot ask for a certificate; its own port 12345, for the probes, which no
network policy opens.

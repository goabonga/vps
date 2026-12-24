# grafana

The pages that show the measures and the logs.

<!-- BEGIN component grafana -->

|  |  |
| --- | --- |
| Runs | grafana `13.4.1`, ghostunnel `v1.12.0-distroless` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md), [`prometheus`](prometheus.md), [`loki`](loki.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/certificate.yaml), [`dashboards/certificates.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/certificates.json), [`dashboards/cluster.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/cluster.json), [`dashboards/flux.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/flux.json), [`dashboards/logs.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/logs.json), [`dashboards/node.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/node.json), [`dashboards.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards.yaml), [`datasources.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/datasources.yaml), [`deployment.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/deployment.yaml), [`grafana.ini`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/grafana.ini), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/policies.yaml) |

<!-- END -->

Everything comes from the files: the settings, the two sources and the dashboards of the node, the
cluster, Flux, the certificates and the logs. **A change made in its pages is refused or lost.**

- The password of `admin` is made when the pod starts and lives in its memory. No Secret holds it,
  and a new pod has a new one. The sessions go away with the pod too: there is no volume.
- Grafana reads the certificate of a source at its start only. Two ghostunnel sidecars call
  Prometheus and Loki in its place, and read a renewed certificate every minute.
- **Nothing outside of the cluster reaches it yet.**
- It sends nothing to the Internet and downloads nothing: its network policy only opens the two
  sources and the DNS. Its own measures are off: anyone who reaches its port could read them.

Not in mutual TLS: Grafana serves HTTPS and asks for the password, not for a certificate.

# loki

The logs of the cluster, kept for 14 days.

<!-- BEGIN component loki -->

|  |  |
| --- | --- |
| Runs | loki `3.7.11`, ghostunnel `v1.12.0-distroless` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it stays in the cluster |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/loki/certificate.yaml), [`loki.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/loki/loki.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/loki/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/loki/release.yaml) |

<!-- END -->

One process, with its data in files on a volume of the server.

- Only a client with the certificate of `alloy.monitoring.svc` or `grafana.monitoring.svc` can call
  it. Loki cannot check a name, so a [ghostunnel](https://ghostunnel.dev) sidecar does it.
- The compactor deletes the logs older than `retention_period`, about two hours later.
- k3s does not enforce the size of the volume. Loki refuses more than 1 MB of logs per second
  instead, so that a container that logs without end cannot fill the disk fast.
- Change the format of its data with a new entry in `schema_config`. Never edit one that has data.

Not in mutual TLS: the probes of the kubelet. They read the state of the sidecar on a port that no
service nor network policy opens.

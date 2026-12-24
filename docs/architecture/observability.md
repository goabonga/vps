# Observability

```mermaid
flowchart LR
  journal["journal of the server"] --> alloy
  logs["logs of the pods"] --> alloy
  kubelet["kubelet, cluster"] --> alloy
  services["measures of the services"] --> alloy
  alloy["Alloy"] -- "logs" --> loki["Loki<br>14 days"]
  alloy -- "measures" --> prom["Prometheus<br>15 days or 2 GB"]
  loki --> grafana["Grafana"]
  prom --> grafana
  prom --> rules["alert rules"]
```

- **One collector.** [Alloy](../reference/components/alloy.md) fetches everything and pushes it.
  [Prometheus](../reference/components/prometheus.md) scrapes nothing.
- **Only useful series.** Alloy keeps the ones that a dashboard or an alert can use, since the server is
  small.
- **Certificates again.** Loki and Prometheus only answer to Alloy and Grafana, by their name.
- **Grafana keeps nothing.** Its [sources and dashboards](../reference/components/grafana.md) come from
  Git, and its password changes with each pod.

Nine [alert rules](../reference/components/prometheus.md#alerts) watch the disk, the memory, the
certificates, Flux, the backups and the collection itself. **Nothing sends them**: someone must look.

## What cannot be seen

- The api, the page and the worker serve no measures of their own yet. The gateway counts and times what the
  first two answer. The worker only has its logs and the use of its container.
- Redis, external-secrets and Grafana are not measured either, except the use of their containers.
- The size of a volume is not known: they all share the disk of the server, whose room is measured.
- step-ca is not measured. cert-manager tells which certificate is not ready.
- When the server is down, the monitoring is down with it: it runs on the same machine.

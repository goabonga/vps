# One collector, which pushes

## Context

The logs and the measures of everything must reach Loki and Prometheus. Reading them needs wide
access: every pod, the kubelet, the journal of the server.

## Choice

Alloy collects the logs and the measures, and pushes them. Prometheus and Loki only receive, and
only know two callers. Alloy keeps the series that a dashboard or an alert can use.

## Consequences

- One program must reach everything, and the others almost nothing.
- A new measure of a known program must be added to a list.
- The logs of every pod go through it: no service may log a secret.

Pull requests: [#77](https://github.com/goabonga/vps/pull/77).

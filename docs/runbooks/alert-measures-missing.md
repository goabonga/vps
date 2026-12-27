# Nothing measures the server

**First: check that the site answers. The other alerts are blind until this one ends.**

| | |
| --- | --- |
| Identifier | `RB-alert-measures-missing` |
| Use it when | the alert `MeasuresMissing` is on, or the graphs of Grafana are empty |
| Who, access | the owner, with SSH on the server |
| Pipeline | [`restart`](../operations/run-a-runbook.md) of `alloy` or `prometheus`, with an approval |
| Impact | none for the visitors. No alert can start meanwhile |
| Duration | 10 to 20 minutes, estimated |
| Last verified | deduced from the code. That nothing is lost when Alloy restarts: `tests/alloy` |

If Prometheus itself is down, this alert does not even show: the empty graphs are the only sign.

## Check first

[Connect](index.md#connect), then:

```sh
df -h /
kubectl -n monitoring get pods
kubectl -n monitoring get certificates
```

- The disk is full: go to [The disk fills up](alert-disk-almost-full.md).
- A certificate is not `True`: go to [A certificate is not renewed](alert-certificate-not-renewed.md).

## Steps

1. Alloy collects, Prometheus keeps. Read why the one that is not ready stopped:

    ```sh
    kubectl -n monitoring logs alloy-0 --all-containers --tail=50
    kubectl -n monitoring logs prometheus-0 --tail=50
    ```

2. Restart the one that fails. Prometheus keeps its measures, Alloy goes on where it was:

    ```sh
    kubectl -n monitoring delete pod alloy-0        # or prometheus-0
    kubectl -n monitoring get pods --watch          # until it is ready, then Ctrl-C
    ```

## It worked when

This prints a number, and the alert goes away:

```sh
kubectl -n monitoring exec prometheus-0 -- promtool query instant \
  --http.config.file=/etc/prometheus/probe.yaml https://localhost:9090 'node_memory_MemAvailable_bytes'
```

## Go back

Nothing to undo.

## If it fails

`OOMKilled` leads to [A pod restarts](pod-restarts.md). A failure since the last deployment leads to
[Go back to an earlier version](go-back.md). Until it is repaired, look by hand twice a day:
`df -h /`, `free -m`, and the pods.

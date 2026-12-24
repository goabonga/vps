# The alerts do not reach Alertmanager

**First: look at the other alerts. No email can be sent, not even for this one.**

| | |
| --- | --- |
| Identifier | `RB-alert-alertmanager-unreachable` |
| Use it when | the alert `AlertmanagerUnreachable` is on: Prometheus cannot give its alerts to Alertmanager, or Alertmanager is not measured, for 10 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | [`restart`](../operations/run-a-runbook.md) of `prometheus` for step 3, with an approval. The rest by hand |
| Impact | none for the visitors. The alerts are only seen in Prometheus and in Grafana |
| Duration | 10 to 20 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

The alert `MeasuresMissing` is on too: follow [Nothing measures the server](alert-measures-missing.md) instead, this one
is only its consequence.

[Connect](index.md#connect), then:

```sh
kubectl -n monitoring get pods,certificates
kubectl -n monitoring describe deployment alertmanager | tail -20
```

## Steps

1. A certificate is not `True`: go to [A certificate is not renewed](alert-certificate-not-renewed.md).
2. The pod of Alertmanager is not ready: read why, then restart it. A new pod forgets the silences, and says once more what
   is still wrong:

    ```sh
    kubectl -n monitoring logs deployment/alertmanager --tail=50
    kubectl -n monitoring delete pod -l app.kubernetes.io/name=alertmanager
    kubectl -n monitoring get pods --watch          # until it is ready, then Ctrl-C
    ```

3. It is ready: read what Prometheus says of it. A certificate that is refused, or no answer, leads to a restart of
   Prometheus, which keeps its measures:

    ```sh
    kubectl -n monitoring logs prometheus-0 --tail=200 | grep -i alertmanager
    kubectl -n monitoring delete pod prometheus-0
    ```

## It worked when

This prints `1`, and the alert goes away after about 10 minutes without an error:

```sh
kubectl -n monitoring exec prometheus-0 -- promtool query instant \
  --http.config.file=/etc/prometheus/probe.yaml https://localhost:9090 'up{job="alertmanager"}'
```

Once a mail server is set, `scripts/alert-email.py test` proves the end of the way.

## Go back

Nothing to undo.

## If it fails

A failure since the last deployment leads to [Go back to an earlier version](go-back.md). Until it is repaired, look at the
[alerts](../operations/daily.md#look-at-the-alerts) yourself, at least once a day.

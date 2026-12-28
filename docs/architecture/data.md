# Data

| Program | Holds | Who may use it | Used today |
| --- | --- | --- | --- |
| [PostgreSQL](../reference/components/postgresql.md) | the database `vps` | certificates of `api.vps.svc`, `bdd.vps.svc` and `run.vps.svc`; to read only, of `backup.postgresql.svc` | by the migrations and the api, without a table yet |
| the same | the database `auth` | certificate of `auth.auth.svc` | by the accounts |
| [Redis](../reference/components/redis.md) | the tasks of the worker and their results. The sessions of the page, encrypted, where its sign-in is on | certificate of `run.vps.svc`, or of `ssr.vps.svc` | by the worker: nothing sends tasks. By the ssr with the sign-in |
| [OpenBao](../reference/components/openbao.md) | the secrets of the applications | certificate of each application | by the accounts, Alertmanager and the backups |
| [Loki](../reference/components/loki.md) | logs, 14 days | Alloy, Grafana | yes |
| [Prometheus](../reference/components/prometheus.md) | measures, 15 days or 2 GB | Alloy, Grafana | yes |

All of them write on volumes of the local disk of the server (the storage of k3s). k3s does not enforce
the size of a volume, so each program limits itself where it can.

PostgreSQL and OpenBao are copied every 5 minutes out of the server, in production only: the
[backup](../operations/backup.md) page says how to restore them, what can be made again and what cannot.

## What survives what

| Event | Effect on the data |
| --- | --- |
| A pod restarts | kept. Redis may lose its last second if it crashed |
| k3s or the server restarts | kept |
| A component is removed from `kubernetes/` | kept, but for Prometheus, which is removed. Its volume is made to stay |
| The object `Cluster` of PostgreSQL is deleted by hand | **lost** |
| The server is reinstalled or its disk fails | **lost** |

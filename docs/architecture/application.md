# Application

A small application of four services, in `application/`. It mostly proves that the whole platform
works: images, charts, certificates, queue, database, gateway.

```mermaid
flowchart LR
  browser["browser"] -- "goabonga.com" --> ssr["ssr<br>serves the page"]
  browser -- "api.goabonga.com" --> api["api"]
  run["run<br>worker"] --> redis[("Redis")]
  api -. "nothing yet" .-> redis
  api --> postgresql[("PostgreSQL")]
  bdd["bdd<br>migrations"] --> postgresql
```

| Service | What it does today |
| --- | --- |
| `api` | FastAPI: `/api/health`, `/api/ready` (does the database answer?), `/api/version` and its documentation on `/api/docs` |
| `ssr` | sends the page, with its configuration. The browser calls the api. Where [the sign-in](../operations/accounts.md#turn-the-sign-in-of-the-page-on) is on, which is in development only, it signs people in, and calls the api for them |
| `auth` | the accounts of the applications: [an OpenID provider](accounts.md), whose console is in the VPN only. Grafana is its only application |
| `run` | a Celery worker with one task, which gives its version |

The page is a React app, `application/web/`. It has no image of its own: the image of the ssr holds its
build. Its configuration is written in the page when it is served, so the same image runs everywhere.

`application/bdd/` holds the models and the sessions of the database, which the api and the worker share, and
its migrations, which a job runs before the api. There is no table yet, and the worker does not connect to the
database yet.

## From the sources to the cluster

1. multicz gives each service and each chart its own version. A release of the web app releases the ssr,
   and a release of a service releases its chart.
2. The images go to `ghcr.io/goabonga/vps-<service>` and the charts to
   `oci://ghcr.io/goabonga/charts/vps-<service>`.
3. The cluster changes when `kubernetes/components/vps-<service>/source.yaml` names the new chart.

**The third step is made by hand**: a release of the application alone deploys nothing. See
[Deploy a new version of the application](../operations/deploy.md#deploy-a-new-version-of-the-application).

How to develop the services, their variables and their charts are in
[application/README.md](https://github.com/goabonga/vps/blob/main/application/README.md).

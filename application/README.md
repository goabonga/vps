# application

The application that runs in the cluster of the VPS: a [uv](https://docs.astral.sh/uv/)
workspace of its own, apart from the tools that deploy the server.

| Service | Directory | Role |
| --- | --- | --- |
| `api` | `api/` | the HTTP API (FastAPI), under `/api` |
| `ssr` | `ssr/` | the server of the page (FastAPI and Jinja) |
| `run` | `run/` | the background worker (Celery), which takes its tasks from Redis |

The page itself is the web app of `web/` (React, TypeScript): it has no image of its own, the
one of the ssr embeds its build.

Each service holds its sources (`src/`), its tests (`tests/`), its image (`Dockerfile`) and
its Helm chart (`charts/`).

## Development

It needs uv, which installs Python when it is missing, node 22 or 24 (the versions are in
`web/package.json`), and `make`:

```sh
cd application
make install
make run-api    # http://127.0.0.1:8000, its documentation is on /api/docs
make run-web    # http://127.0.0.1:5173, the web app alone, which calls run-api
```

The worker needs a Redis, which `compose.yaml` runs with Docker:

```sh
make run-redis
make run-run    # in another terminal
```

`make help` lists the other targets. Before proposing a change:

```sh
make format-check lint typecheck test
make chart-lint   # needs helm
```

To see the page as the ssr renders it, allow its origin in the api:

```sh
CORS_ORIGINS=http://127.0.0.1:8001 make run-api
API_URL=http://127.0.0.1:8000 make run-ssr   # http://127.0.0.1:8001
```

The functional tests (`tests/functional/`) start their service on a free port. To run them
against another one, such as a container, give its address:

```sh
API_BASE_URL=http://127.0.0.1:8000 uv run --all-packages pytest api/tests/functional
SSR_BASE_URL=http://127.0.0.1:8001 uv run --all-packages pytest ssr/tests/functional
```

## Testing the services together

`tests/compose.yaml` runs the images of the api, of the page and of the worker with a Redis, with
the rights that they have in the cluster. They only listen on this machine:

```sh
make images stack   # the page is on http://127.0.0.1:8001
make test-stack     # the integration tests, tests/integration/: they need Chrome or Chromium
make zap-page zap-api
make scan-images    # needs trivy
make stop-stack
```

- The integration tests open the page in a real browser, with and without the api, check which
  origins the api accepts, and send a task to the worker through Redis.
- [OWASP ZAP](https://www.zaproxy.org) looks at the page and its files (`zap-page`), then attacks
  every route that the OpenAPI schema of the api describes (`zap-api`). A warning is a failure,
  unless `tests/zap/` gives a reason to ignore its rule. A new route is attacked without any
  change here. ZAP runs in a network without a way out: it only reaches these containers.
- `scan-images` fails on a known vulnerability, high or critical, that has a fix, and on a secret
  left in an image.

## The api

| Path | Answer |
| --- | --- |
| `/api/health` | `{"status": "ok"}`, for the probes of Kubernetes |
| `/api/version` | the name and the version of the api |
| `/api/docs` | its documentation |

`CORS_ORIGINS` lists the origins, separated by commas, whose pages may call it. There are
none by default.

Its image has no shell and no package manager, and does not run as root:

```sh
make images        # builds vps-api:test, vps-ssr:test and vps-run:test
make test-images   # runs the functional tests against them
```

Its chart, `api/charts/vps-api`, deploys the image of its `appVersion`. With
`ciliumNetworkPolicy.enabled`, a pod only accepts calls on its port from the pods of its
namespace, and only reaches the DNS of the cluster. It can also have the mutual TLS described
below.

## The page

| Path | Answer |
| --- | --- |
| `/` | the page, with its configuration |
| `/assets/` | the files of the web app |
| `/health` | `{"status": "ok"}`, for the probes of Kubernetes |

The page shows the health and the version of the api, which the browser calls itself.
`API_URL` is where it finds the api, such as `https://api.example.com`: empty, it is the origin
of the page. The ssr writes it in the page when it answers, so the same image runs everywhere.
On another origin, `CORS_ORIGINS` of the api must name the one of the page. The
`Content-Security-Policy` of the page only lets it call its origin and `API_URL`.

Its image is built as the one of the api, after the web app. Its chart, `ssr/charts/vps-ssr`,
takes `API_URL` from `apiUrl`, and has the same network policy.

It can also have the mutual TLS described below.

## Mutual TLS

The charts of the api and of the ssr have the same settings. With `mtls.enabled`, a
[ghostunnel](https://ghostunnel.dev) sidecar serves the port of the service in HTTPS, and the
service itself only listens inside its pod. `mtls.secretName` is the secret with `tls.crt`,
`tls.key` and `ca.crt`: a renewed certificate is used within a minute, without a restart.

- `mtls.allowedDnsNames` lists who may call: a client without a certificate of the same
  authority that has one of these names is refused. An empty list is an error.
- `mtls.forGateway` is for a service that the gateway of Cilium calls. The gateway checks the
  certificate of the service, but has none to show: the sidecar asks for none, and the network
  policy, which must be enabled, only lets the gateway in.

The probes of the kubelet, which has no certificate, use another port, in clear.

## The worker

It has one task, `vps-run.version`, which gives the name and the version of the worker:
enough to know that the queue works. No service sends it yet.

| Variable | Value |
| --- | --- |
| `REDIS_URL` | the Redis of the queue and of the results, `redis://127.0.0.1:6379/0` by default |
| `REDIS_TLS_CA_FILE` | the authority that signed the certificate of Redis |
| `REDIS_TLS_CERT_FILE`, `REDIS_TLS_KEY_FILE` | the certificate of the worker and its key |
| `WORKER_CONCURRENCY` | how many tasks at the same time, 1 by default |

With an address in `rediss://`, the worker checks the certificate and the name of Redis. It
reads the files again at each new connection, so a renewed certificate needs no restart. TLS
only checks certificates when a connection opens: one that is open stays open, even after
the end of its certificate, until Redis or the worker closes it.

It has no port, so its probes read a file that the worker touches every 5 seconds while it
listens to its queue:

- without a connection to Redis, it is not ready, but it is alive: it tries again by itself;
- when the file is older than 60 seconds, the worker is stuck and Kubernetes restarts it.

Its functional tests use the `redis-server` of the machine, or Docker when there is none.
`make test-images` runs them against the image.

Its chart, `run/charts/vps-run`, deploys the image of its `appVersion`. `mtls.enabled` mounts
the secret `mtls.secretName` (`tls.crt`, `tls.key`, `ca.crt`) and connects to Redis with it.
With `ciliumNetworkPolicy.enabled`, nothing reaches a pod, and it only reaches the DNS of the
cluster and Redis.

## Versions

multicz gives each service and each chart its own version, tag and changelog: `api-v*`,
`chart-api-v*`, `ssr-v*`, `chart-ssr-v*`, `run-v*`, `chart-run-v*` and `web-v*`. A release of a service also releases
its chart, which deploys it. A release of the web app releases the ssr, which embeds it.

The `release` workflow then publishes what their `multicz.component.toml` declares: the images on
`ghcr.io/goabonga/vps-<service>`, and the charts on
`oci://ghcr.io/goabonga/charts/vps-<service>`.

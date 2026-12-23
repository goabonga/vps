# application

The application that runs in the cluster of the VPS: a [uv](https://docs.astral.sh/uv/)
workspace of its own, apart from the tools that deploy the server.

| Service | Directory | Role |
| --- | --- | --- |
| `api` | `api/` | the HTTP API (FastAPI), under `/api` |
| `ssr` | `ssr/` | the server of the page (FastAPI and Jinja) |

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
make images        # builds vps-api:test and vps-ssr:test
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

## Versions

multicz gives each service and each chart its own version, tag and changelog: `api-v*`,
`chart-api-v*`, `ssr-v*`, `chart-ssr-v*`, and `web-v*`. A release of a service also releases
its chart, which deploys it. A release of the web app releases the ssr, which embeds it.

The `release` workflow then publishes what `multicz.toml` declares for them: the images on
`ghcr.io/goabonga/vps-<service>`, and the charts on
`oci://ghcr.io/goabonga/charts/vps-<service>`.

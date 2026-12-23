# application

The application that runs in the cluster of the VPS: a [uv](https://docs.astral.sh/uv/)
workspace of its own, apart from the tools that deploy the server.

| Service | Directory | Role |
| --- | --- | --- |
| `api` | `api/` | the HTTP API (FastAPI), under `/api` |

Each service holds its sources (`src/`), its tests (`tests/`), its image (`Dockerfile`) and
its Helm chart (`charts/`).

## Development

It needs uv, which installs Python when it is missing, and `make`:

```sh
cd application
make install
make run-api    # http://127.0.0.1:8000, its documentation is on /api/docs
```

`make help` lists the other targets. Before proposing a change:

```sh
make format-check lint typecheck test
make chart-lint   # needs helm
```

The functional tests (`tests/functional/`) start the api on a free port. To run them against
another one, such as a container, give its address:

```sh
API_BASE_URL=http://127.0.0.1:8000 uv run --all-packages pytest api/tests/functional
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
make images        # builds vps-api:test
make test-images   # runs the functional tests against it
```

Its chart, `api/charts/vps-api`, deploys the image of its `appVersion`. With
`ciliumNetworkPolicy.enabled`, a pod only accepts calls on its port from the pods of its
namespace, and only reaches the DNS of the cluster.

## Versions

multicz gives each service and each chart its own version, tag and changelog: `api-v*` and
`chart-api-v*`. A release of the api also releases its chart, which deploys it.

The `release` workflow then publishes what `multicz.toml` declares for them: the image on
`ghcr.io/goabonga/vps-api`, and the chart on `oci://ghcr.io/goabonga/charts/vps-api`.

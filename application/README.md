# application

The application that runs in the cluster of the VPS: a [uv](https://docs.astral.sh/uv/)
workspace of its own, apart from the tools that deploy the server.

| Service | Directory | Role |
| --- | --- | --- |
| `api` | `api/` | the HTTP API (FastAPI), under `/api` |
| `auth` | `auth/` | the accounts of the applications: an OpenID provider (FastAPI and Jinja) |
| `ssr` | `ssr/` | the server of the page (FastAPI and Jinja) |
| `run` | `run/` | the background worker (Celery), which takes its tasks from Redis |
| `bdd` | `bdd/` | the models (SQLAlchemy), the sessions and the migrations (Alembic) of the database |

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
make run-postgresql          # needs Docker
make migrate                 # in another terminal
make run-api                 # http://127.0.0.1:8000, its documentation is on /api/docs
make run-web                 # http://127.0.0.1:5173, the web app alone, which calls run-api
```

The worker needs a Redis, which `compose.yaml` runs too:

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

### The console with its accounts

`make run-web` is enough for the console: `guest` logs in without an account, and `login` with an email
address says that there are no accounts. `make run-api` is only for `systemctl status`.

To try the sign-in and the sign-up too:

```sh
make run-local   # http://localhost:8001, needs Docker for PostgreSQL and Redis
```

1. Open `http://localhost:8001`, and log in as `guest`.
2. Type `adduser somebody@example.org`: the email is printed in the terminal of `make run-local`.
3. Open its link, and choose a password. Then log in with the address.

`application/local.py` starts the accounts (port 8002, and 8003 for the api), the api (8004) and the ssr. All
of it listens on 127.0.0.1. The secrets are made at each start, the accounts are in the database `auth_local`,
emptied at each start, and the emails go to a small server of the program, that sends nothing. Ctrl+C stops the
services, and `docker compose stop` the two containers. With `DATABASE_URL` and `REDIS_URL`, it uses these ones
and needs no Docker.

Use `localhost`, not `127.0.0.1`: the cookies are the ones of production, `__Host-` and `Secure`, and a browser
only takes them without TLS from that name. Firefox and Chrome do, Safari may not.

### The tests

The functional tests (`tests/functional/`) start their service on a free port. To run them
against another one, such as a container, give its address:

```sh
API_BASE_URL=http://127.0.0.1:8000 uv run --all-packages pytest api/tests/functional
SSR_BASE_URL=http://127.0.0.1:8001 uv run --all-packages pytest ssr/tests/functional
```

A test that asks for the fixture `database_url` gets a PostgreSQL database of its own, after
every migration. The server is the one of the machine (`initdb` and `postgres` in the `PATH`),
or Docker when there is none.

## Testing the services together

`tests/compose.yaml` runs the images of the api, of the page and of the worker with a Redis and a
PostgreSQL, after the migrations, with the rights that they have in the cluster. They only listen
on this machine:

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
| `/api/health` | `{"status": "ok"}`: the api is alive |
| `/api/ready` | the same when the database answers, else a status 503 |
| `/api/version` | the name and the version of the api |
| `/api/docs` | its documentation |

`CORS_ORIGINS` lists the origins, separated by commas, whose pages may call it. There are
none by default. The database is the one of `DATABASE_URL` (see [The database](#the-database)):
while it does not answer, the api is not ready, but Kubernetes does not restart it.

### Who calls the api

With `ACCOUNTS_URL`, the api asks [the accounts](#the-accounts) about the token of each request, and has two
more routes. Without it, they do not exist, and nothing else changes.

| Path | Answer |
| --- | --- |
| `/api/me` | the identifier and the roles of who signed in |
| `/api/admin` | `{"status": "ok"}` for the role `admin`, else a status 403 |

| Variable | Value |
| --- | --- |
| `ACCOUNTS_URL` | the internal port of the accounts, such as `http://127.0.0.1:8001` |
| `ACCOUNTS_CLIENT` | the id of the api among their clients, `vps-api` by default. It declares the role `admin` |
| `ACCOUNTS_SECRET_FILE` | the file with the secret of this client. It is read at each request |
| `ACCOUNTS_TLS_CA_FILE` | the authority that signed the certificate of the accounts. With `https://`, the three files are needed |
| `ACCOUNTS_TLS_CERT_FILE`, `ACCOUNTS_TLS_KEY_FILE` | the certificate of the api and its key. Renewed ones need no restart |

- A token goes in `Authorization: Bearer`. A cookie is never read.
- Nothing is kept: a sign-out, or a role that was taken away, counts at the next request.
- 401 when the token is not worth anything, or is not for this api. 503 when the accounts did not answer within 2
  seconds: the signature is not checked instead, since it does not say who signed out.
- `/api/health`, `/api/ready` and `/api/version` do not ask the accounts.

A route that needs somebody takes a `SignedIn` (`vps_api.accounts`). One that needs a role takes
`Annotated[Person, Depends(has_role("admin"))]`. Both go in the router `personal`, which refuses who did not
sign in even when the route forgets to ask. A test lists every route with what it asks for.

Its image has no shell and no package manager, and does not run as root:

```sh
make images        # builds vps-<service>:test for each of them
make test-images   # runs the functional tests against them
```

Its chart, `api/charts/vps-api`, deploys the image of its `appVersion`. With
`ciliumNetworkPolicy.enabled`, a pod only accepts calls on its port from the pods of its
namespace, and only reaches the DNS of the cluster and PostgreSQL. `database.mtls.enabled`
connects to it with the certificate of the secret `database.mtls.secretName`. It can also have
the mutual TLS described below.

`accounts.enabled` gives it the variables of [Who calls the api](#who-calls-the-api). It starts without the
secret `accounts.secretName`, and refuses who signed in until it is there. `internal.enabled` adds a port to the
service, for the other services of the application: it always asks for a certificate, and names who may call.

## The accounts

`auth` signs the users in for the applications. [Its page](../docs/architecture/accounts.md) says how it
works and how an application uses it. It needs a database of its own and a key:

```sh
export DATABASE_URL=postgresql://auth@127.0.0.1:5432/auth
export AUTH_ENCRYPTION_KEYS_FILE=$HOME/.vps-auth-keys
openssl rand -base64 32 > "$AUTH_ENCRYPTION_KEYS_FILE"
uv run --all-packages alembic --config auth/alembic.ini upgrade head
uv run --all-packages python -m vps_auth.main    # http://localhost:8000
uv run --all-packages python -m vps_auth.admin invite somebody@example.org --administrator
```

| Variable | Value |
| --- | --- |
| `AUTH_ISSUER` | where the browsers find it, `http://localhost:8000` by default |
| `AUTH_ENCRYPTION_KEYS_FILE` | 32 random bytes in base64 on each line. The first key encrypts, the others still read |
| `AUTH_SETTINGS` | a JSON file: `product_name`, `sign_up`, `second_factor`, `personal_token_days`, `limits`, `own_domains` and `clients` |
| `AUTH_CLIENT_SECRETS` | a directory with a file for each client, named by its id: 32 characters or more |
| `SMTP_DIRECTORY` | a directory with the files `host`, `port`, `from`, `username` and `password`. Without them, no email is sent, and the sign-up and the recovery stay closed |
| `AUTH_ADDRESS_HEADER` | the header at the end of which the proxy in front writes who calls. Only behind such a proxy |
| `AUTH_HOST`, `AUTH_PORT` | `127.0.0.1` and 8000 by default |
| `AUTH_INTERNAL_HOST`, `AUTH_INTERNAL_PORT` | `127.0.0.1` and 8001 by default |
| `AUTH_CONSOLE_ADDRESS` | where the browsers find [the console](../docs/architecture/accounts-console.md). Without it, there is none |
| `AUTH_CONSOLE_PORT` | 8002 by default, on `AUTH_HOST` |

A client has an `id`, a `name`, its `redirect_uris`, and if needed `post_logout_redirect_uris`,
`backchannel_logout_uri`, `audiences` (who receives its tokens), `scopes` (`openid`, `email`, `roles`),
`first_party`, which skips the question to the user, `roles` (the names of its roles), `second_factor`,
`personal_tokens`, `token_scopes`, and `service_scopes`: the scopes of a service, each with the words that
people read. Another client that calls it has them in its `scopes`, as `service:scope`. `authorization_challenge`
lets an application of ours ask for the password on its own page, and `sign_up_uri` is its page where the link of
a sign-up leads. A program without a browser has `device`, and neither `redirect_uris`
nor a file in `AUTH_CLIENT_SECRETS`. A setting that is not known, or not safe, keeps the
service from starting.

`limits` has the ones that depend on how many people use the service: `requests_a_second`, `pages_a_second` and
others, with [their values](../docs/reference/accounts.md#the-limits).

`python -m vps_auth.admin` has the commands `invite`, `show`, `disable`, `enable`, `sign-out`,
`reset-factors`, `forget-addresses`, `export`, `delete`, `replace-keys` and `group`, which changes the
groups and their roles. After `replace-keys`, the service reads the new key within a minute: what it signs
meanwhile is refused, and the person signs in again.

The emails are templates in `auth/src/vps_auth/emails/`: a text and an MJML for each one. `make emails`
compiles their HTML, which is committed; a test fails when it is late.

Its functional tests open the pages in a real browser: Chrome or Chromium of the machine, or the one that
`BROWSER` names.

Its chart, `auth/charts/vps-auth`, runs the migrations before each new version. `secrets` names the
secrets of the variables above. The mutual TLS described below has a second port, `internal`, for the
applications that check their tokens: it always asks for a certificate.

With `mtls.forGateway`, the gateway must write itself, at the end of `X-Forwarded-For`, the address of who
calls: the limits count by it. Without an address there, the service refuses the request. To check a gateway,
send one that is false: the page answers 200 when the gateway wrote its own after it or in its place, and 400
when it let the false one through.

```sh
curl -o /dev/null -w '%{http_code}\n' -H 'X-Forwarded-For: false' https://auth.example.org/sign-in
```

## The database

`vps_bdd` is a package that the api and the worker share.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | the PostgreSQL, `postgresql://vps@127.0.0.1:5432/vps` by default |
| `DATABASE_TLS_CA_FILE` | the authority that signed the certificate of PostgreSQL |
| `DATABASE_TLS_CERT_FILE`, `DATABASE_TLS_KEY_FILE` | the certificate of the client and its key |

With the three files, the client and the server check each other, without a password. The files
are read at each new connection, so a renewed certificate needs no restart. A process opens at
most 5 connections, and the accounts 6 with their console: the server of the cluster takes 30 in
all.

To add a table, write its model in a new module of `bdd/src/vps_bdd/models/`, then its
migration, and read what Alembic wrote before keeping it:

```sh
make migration m="add the links"
make migrate
```

A route of the api takes a `DatabaseSession` (`vps_api.database`) and commits itself. A task of
the worker opens one with `sessions.begin()` (`vps_run.database`), which commits at the end, and
needs `database.enabled` in the chart.

The image `vps-bdd` runs the migrations, and its chart, `bdd/charts/vps-bdd`, makes a job of
it for each release. They run in one transaction: when one fails, the database stays as it was,
and so does the release. The previous api and worker still run meanwhile, so a migration only
adds what they can ignore. What they use is removed by a later release, once nothing uses it.
`migration_checks.py` checks it on a real PostgreSQL, for each migration, with its way back.
A cluster only runs `downgrade` when somebody asks for it: see `docs/operations/migrations.md`.

## The page

| Path | Answer |
| --- | --- |
| `/` | the page, with its configuration |
| `/assets/` | the files of the web app |
| `/health` | `{"status": "ok"}`, for the probes of Kubernetes |

The page is a console. It opens on a login, where `guest` needs no account and tells the server nothing. The
commands have the names of Linux: `help` lists them, and `man` explains one. They are in
`web/src/console/commands.ts`, and what the page says of its owner is in `web/src/about.ts`.
`systemctl status` shows the health and the version of the api, which the browser calls itself.
`API_URL` is where it finds the api, such as `https://api.example.com`: empty, it is the origin
of the page. The ssr writes it in the page when it answers, so the same image runs everywhere.
On another origin, `CORS_ORIGINS` of the api must name the one of the page. The
`Content-Security-Policy` of the page only lets it run its own files, and call its origin and `API_URL`.

Its image is built as the one of the api, after the web app. Its chart, `ssr/charts/vps-ssr`,
takes `API_URL` from `apiUrl`, and has the same network policy.

It can also have the mutual TLS described below.

### Who signs in

With `SIGN_IN_ISSUER`, people sign in with [the accounts](#the-accounts). Without it, none of this exists.

The ssr is the application that the accounts know. The browser never has a token: it has a cookie, that only
names a session of the ssr. The page then calls its own origin only, and the ssr calls the api.

| Path | Answer |
| --- | --- |
| `/sign-in?back=/` | leads to the accounts, then back to this path of the site |
| `/sign-in/back` | where the accounts send the browser back. It opens the session |
| `/sign-up` | leads to the page of the accounts that opens one, when `SIGN_UP` is `true`. The person then comes back to the site and signs in |
| `POST /sign-out` | ends the session and its tokens, and gives the address where the session of the accounts ends: `{"next": "https://..."}`. It is empty after a sign-in on the page, which leaves none there |
| `POST /sign-in/password`, `/sign-in/code` | what is typed in the console, with `SIGN_IN_ON_PAGE`: the ssr asks the accounts, and opens the session |
| `POST /sign-up/email`, `/sign-up/link`, `/sign-up/password` | the same for a new account |
| `POST /sign-in/ended` | the accounts say there that a session is over |
| `/api/me` | the answer of the api, for who signed in. 401 for nobody |
| `/api/health`, `/api/version` | the answers of the api, for everybody |

No other path of the api is reached through the ssr.

| Variable | Value |
| --- | --- |
| `SIGN_IN_ISSUER` | where the browser and the ssr reach the accounts, such as `https://auth.example.com` |
| `SIGN_IN_ADDRESS` | where the browser reaches the page, such as `https://example.com` |
| `SIGN_IN_CLIENT` | the id of the ssr among the clients of the accounts, `vps-ssr` by default |
| `SIGN_IN_SECRET_FILE` | the file with the secret of this client |
| `SIGN_IN_KEYS_FILE` | the file with the keys of the sessions: 32 bytes in base64 on each line, the newest first |
| `SIGN_IN_CA_FILE` | the authority of the certificate of the accounts, when it is not a public one |
| `SIGN_UP` | `true` when the accounts let anybody open one, `false` by default |
| `SIGN_IN_ON_PAGE` | `true` to type the password in the console, `false` by default: the page then leads to the accounts. [Why, and what it costs](../docs/decisions/password-on-our-page.md) |
| `ADDRESS_HEADER` | the header at the end of which the proxy in front writes who calls. Only behind such a proxy. The accounts count the tries by this address |
| `INTERNAL_API_URL` | where the ssr reaches the api |
| `REDIS_URL` | the Redis of the sessions. Every key that the ssr writes starts with `vps-ssr:` |
| `INTERNAL_TLS_CA_FILE`, `INTERNAL_TLS_CERT_FILE`, `INTERNAL_TLS_KEY_FILE` | mutual TLS with the api and with Redis. With `https://` and `rediss://`, the three files are needed |

The accounts must know this client: the scopes `openid` and `roles`, the api among its `audiences`,
`<address>/sign-in/back` to come back, `<address>/` after a sign-out, and the address of `/sign-in/ended`.

- A session ends after an hour without a visit, and after 12 hours in any case. One person has at most 10, and
  there are at most 2000.
- Redis has the hash of the identifier of a session, and its tokens encrypted with a key that needs this
  identifier. Who reads or writes Redis can end the sessions, and can neither use nor make one.
- A sign-in that started is in an encrypted cookie for ten minutes: strangers write nothing in Redis.
- `/api/me`, `/sign-out` and what the console sends only answer to the script of the page: `Sec-Fetch-Site`,
  `Origin` and the header `X-Vps-Page` are checked.
- A password that is typed in the console is sent to the accounts and forgotten: it is in no log, no cookie, no
  answer, and not in Redis. The second factor is asked in another request, which an encrypted cookie of ten
  minutes holds together with the first.
- The files are read when they are used. To replace the key of the sessions, add the new one as the first line,
  and remove the old one 12 hours later.
- When the accounts, Redis or a secret are away, the page still answers, and nobody signs in.

In the chart, these are the values of `signIn`. `signIn.onPage` needs `mtls.forGateway`: the address of who types
is the one that the gateway adds to `X-Forwarded-For`. `internal.enabled` adds a port that always asks for a
certificate, for the accounts, which call `/sign-in/ended`.

## Mutual TLS

The charts of the api, of the ssr and of auth have the same settings. With `mtls.enabled`, a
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
cluster and Redis, and PostgreSQL with `database.enabled`.

## Versions

multicz gives each service and each chart its own version, tag and changelog: `api-v*`,
`chart-api-v*`, `ssr-v*`, `chart-ssr-v*`, `run-v*`, `chart-run-v*`, `auth-v*`, `chart-auth-v*`, `bdd-v*`, `chart-bdd-v*` and
`web-v*`. A release of a service also releases its chart, which deploys it. A release of the web
app releases the ssr, which embeds it, and one of the bdd releases the api, the worker and auth.

The `release` workflow then publishes what their `multicz.component.toml` declares: the images on
`ghcr.io/goabonga/vps-<service>`, and the charts on
`oci://ghcr.io/goabonga/charts/vps-<service>`.

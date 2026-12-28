# vps-api

The api of the application, behind the public gateway.

<!-- BEGIN component vps-api -->

|  |  |
| --- | --- |
| Runs | vps-api `0.4.1` |
| Waits for | [`vps`](vps.md), [`gateway`](gateway.md), [`step-issuer`](step-issuer.md), [`vps-bdd`](vps-bdd.md), [`external-secrets`](external-secrets.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-api/certificate.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-api/release.yaml), [`route.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-api/route.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-api/source.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `api_cors_origins` | `["https://vps.test"]` | `["https://goabonga.com"]` |
| `api_name` | `api.vps.test` | `api.goabonga.com` |

<!-- END -->

The gateway is the only one that reaches it, in TLS. Neither the other pods of its namespace nor
the ones of another can.

- `api_cors_origins` lists the pages that may call it from a browser.
- A ghostunnel sidecar holds its certificate, and serves a renewed one within a few minutes, without
  a restart. The api itself only listens inside its pod.
- It reaches [postgresql](postgresql.md) with the same certificate, and waits for the migrations of
  [vps-bdd](vps-bdd.md).
- While the database is away, the api is not ready (`/api/ready`), but it is not restarted. The gateway
  still calls the only pod there is: what needs no database answers, the rest is an error.
- When an upgrade fails, Flux goes back to the previous release. It does not try again before the
  files change.

With `kubernetes/components/sign-in/vps-api` in the place of these files, the api asks [the accounts](vps-auth.md) about
the token of each request, in mutual TLS and with a secret from OpenBao. `/api/me` and `/api/admin` then exist, and the
[ssr](vps-ssr.md) calls the api on a port of its own.

Not in mutual TLS: the call of the [gateway](gateway.md), and the probes of the kubelet, which read
the state of the sidecar on a port that no service nor network policy opens.

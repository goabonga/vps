# vps-ssr

The page of the application, behind the public gateway, and the server that renders it.

<!-- BEGIN component vps-ssr -->

|  |  |
| --- | --- |
| Runs | vps-ssr `0.3.0` |
| Waits for | [`vps`](vps.md), [`gateway`](gateway.md), [`step-issuer`](step-issuer.md), [`external-secrets`](external-secrets.md), [`redis`](redis.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/certificate.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/release.yaml), [`route.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/route.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/source.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `accounts_ca` | `/tls-internal/ca.crt` | `/etc/ssl/certs/ca-certificates.crt` |
| `auth_name` | `auth.dev.goabonga.com` | `auth.goabonga.com` |
| `sign_up` | `false` | `true` |
| `ssr_api_url` | `https://api.vps.test` | `https://api.goabonga.com` |
| `ssr_name` | `vps.test` | `goabonga.com` |
| `ssr_redirected_name` | `www.vps.test` | `www.goabonga.com` |
| `vpn_gateway_address` | `10.8.0.254` | `10.8.0.254` |

<!-- END -->

The name `ssr_redirected_name` only leads to `ssr_name`: the page has one origin, the one that the
api accepts.

- `ssr_api_url` is where the browser finds the api. The page can call nothing else, and
  `api_cors_origins` of [vps-api](vps-api.md) must name the address of the page. Without both, the
  page shows the api as unavailable.
- Both names must be in `gateway_names` of the [gateway](gateway.md).

With `kubernetes/components/sign-in/vps-ssr` in the place of these files, people sign in with
[the accounts](vps-auth.md): see [how to turn it on](../../operations/accounts.md#turn-the-sign-in-of-the-page-on).

- The ssr keeps the sessions in [redis](redis.md), encrypted with a key from [openbao](openbao.md).
- `auth_name`, `vpn_gateway_address` and `accounts_ca` say where it finds the accounts, and which authority it trusts for
  their certificate. The accounts are public, but the ssr calls them through the [gateway of the VPN](gateway-vpn.md), as
  Grafana does: the call does not leave the server.
- It may call the accounts, the internal port of the [api](vps-api.md) and Redis, and nothing else.

Its certificate, its upgrades and what is not in mutual TLS are as for [vps-api](vps-api.md).

# vps-auth

The accounts of the applications: an OpenID provider, public, and its console, for the devices of the VPN only.

<!-- BEGIN component vps-auth -->

|  |  |
| --- | --- |
| Runs | vps-auth `0.1.1` |
| Waits for | [`gateway-vpn`](gateway-vpn.md), [`step-issuer`](step-issuer.md), [`external-secrets`](external-secrets.md), [`postgresql`](postgresql.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/certificate.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/namespace.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/policies.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/release.yaml), [`route.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/route.yaml), [`secret.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/secret.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-auth/source.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `auth_console_name` | `auth.admin.dev.goabonga.com` | `auth.admin.goabonga.com` |
| `auth_name` | `auth.dev.goabonga.com` | `auth.goabonga.com` |
| `grafana_name` | `grafana.dev.goabonga.com` | `grafana.goabonga.com` |
| `sign_up` | `false` | `true` |
| `ssr_name` | `vps.test` | `goabonga.com` |

<!-- END -->

[The accounts](../../architecture/accounts.md) says what the service does, and [how to start it](../../operations/accounts.md)
what the owner makes by hand.

- **`auth_name` answers on both gateways**: the [public one](gateway.md), and the [one of the VPN](gateway-vpn.md) for the
  devices and Grafana.
- **The console only answers in the VPN**, at a name that only the VPN knows. The public gateway accepts this namespace
  for `auth_name` only: a route that somebody would write there for the console is not served. Never give the namespace
  the label `public-gateway: allowed`.
- `auth_name` is the issuer. **It never changes**: the applications check it in each token.
- Its key comes from [openbao](openbao.md) through [external-secrets](external-secrets.md). Without it the pod waits.
  Without a mail server, only the emails are off.
- **Its applications are in `release.yaml`**: today [grafana](grafana.md), with its three roles. Each one proves itself with
  a secret from OpenBao, and the pod waits for all of them.
- **With the sign-in of the page**, `kubernetes/components/sign-in/vps-auth` replaces these files in an environment: two
  more applications, the [ssr](vps-ssr.md) and the [api](vps-api.md), whose secrets the pod waits for too. The sidecar
  `to-ssr` shows the certificate of the accounts to the ssr when they tell it that a session is over.
- The keys that sign the tokens are in its database, encrypted with this key.
- It has a database of its own in [postgresql](postgresql.md), and at most 8 connections. **An update stops the old pod
  first**: less than a minute without an answer.
- **An older image starts on newer tables**, since Flux goes back to it when an upgrade fails: see
  [When a migration fails](../../operations/migrations.md#when-a-migration-fails).
- Its network policy opens PostgreSQL, the DNS, and the ports 465 and 587 of any address out of the cluster, since the
  name of the mail server is secret.
- [alloy](alloy.md) reads its measures on the internal port. [Five alerts](prometheus.md#alerts) watch them.
- It asks for 256 MiB of memory, and may use 736 MiB.

Not in mutual TLS: the calls of the gateway, which has no certificate to show, and the probes of the kubelet.

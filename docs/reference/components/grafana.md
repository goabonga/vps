# grafana

The pages that show the measures and the logs.

<!-- BEGIN component grafana -->

|  |  |
| --- | --- |
| Runs | grafana `13.4.1`, ghostunnel `v1.12.1-distroless` |
| Waits for | [`monitoring`](monitoring.md), [`step-issuer`](step-issuer.md), [`prometheus`](prometheus.md), [`loki`](loki.md), [`gateway-vpn`](gateway-vpn.md), [`external-secrets`](external-secrets.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/certificate.yaml), [`dashboards/application/accounts.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/application/accounts.json), [`dashboards/application/application.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/application/application.json), [`dashboards/data/openbao.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/data/openbao.json), [`dashboards/data/postgresql.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/data/postgresql.json), [`dashboards/home/overview.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/home/overview.json), [`dashboards/observability/collection.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/observability/collection.json), [`dashboards/observability/logs.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/observability/logs.json), [`dashboards/platform/certificates.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/platform/certificates.json), [`dashboards/platform/cluster.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/platform/cluster.json), [`dashboards/platform/flux.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/platform/flux.json), [`dashboards/platform/network.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/platform/network.json), [`dashboards/platform/node.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards/platform/node.json), [`dashboards.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/dashboards.yaml), [`datasources.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/datasources.yaml), [`deployment.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/deployment.yaml), [`grafana.ini`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/grafana.ini), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/policies.yaml), [`route.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/route.yaml), [`secret.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/grafana/secret.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `accounts_ca` | `/run/tls/ca.crt` | `/etc/ssl/certs/ca-certificates.crt` |
| `auth_name` | `auth.dev.goabonga.com` | `auth.goabonga.com` |
| `grafana_name` | `grafana.dev.goabonga.com` | `grafana.goabonga.com` |
| `vpn_gateway_address` | `10.8.0.254` | `10.8.0.254` |

<!-- END -->

Everything comes from the files: the settings, the two sources and the dashboards. **A change made in
its pages is refused or lost.**

## Dashboards

Grafana opens on **Overview**: is everything well, and if not, where to look. The others are in
folders, each one a directory of `kubernetes/components/grafana/dashboards/`:

| Folder | Dashboard | Question |
| --- | --- | --- |
| Platform | Node | is there enough memory, disk and processor? |
| | Cluster | which containers use the most, are close to their limit, or restart? |
| | Flux | is the cluster what Git says? |
| | Certificates | is every certificate valid, and renewed in time? |
| | Network | do the pods reach each other, and find their names? |
| Data | PostgreSQL | does the database answer, and has it room? |
| | OpenBao | can the applications read their secrets? |
| Observability | Logs | what do the pods and the server write? |
| | Collection | are the measures and the logs complete? |
| Application | Application | do the services of the application answer, and how fast? |
| | Accounts | can people sign in, and does somebody attack them? |

Application counts what both gateways answer, to the Internet and to the VPN together: their measures do not tell
one from the other. Accounts never shows who somebody is. Its log only has the attacks, the errors and their
reasons. The log of Application hides the addresses of email and the numbers of the accounts. **The dashboard Logs
hides nothing.**

A service without a dashboard of its own, such as Redis or step-ca, is in Cluster and in Logs: choose its
namespace.

The memory to look at is the one that is **available**. Linux lends unused memory to its cache of files
and takes it back at once, so a console that shows 100 % of memory in use counts this cache too.

[Add to the project](../../operations/extend.md#add-a-dashboard) tells how to add one.

## Who enters

| Way in | Who |
| --- | --- |
| "Sign in with Accounts" | a person of [the accounts](vps-auth.md) whose groups give a role: `admin`, `editor` or `viewer`. **Without a role, nobody enters** |
| the form, as `admin` | the owner, with the [password of the pod](../../operations/daily.md#open-grafana). It works when the accounts do not |

- The three roles are in Git, in the settings of the accounts. Who has them is
  [data](../../operations/accounts.md#let-somebody-in-grafana). `admin` is the one of the organization: the settings of the
  server stay for the local administrator.
- Grafana asks the accounts again every 5 minutes. A role that is taken back, or a session that is ended there, ends here
  within this time.
- It calls them through the [gateway of the VPN](gateway-vpn.md), at their public name, and checks their certificate.
- Both prove themselves with a secret that `scripts/openbao.py share` makes. Without it, Grafana runs, and only its local
  administrator enters. It reads the secret when it starts.

## How it runs

- The password of `admin` is made when the pod starts and lives in its memory. No Secret holds it,
  and a new pod has a new one. The sessions go away with the pod too: there is no volume.
- Grafana reads the certificate of a source at its start only. Two ghostunnel sidecars call
  Prometheus and Loki in its place, and read a renewed certificate every minute.
- Only a device of the VPN reaches it, through [its gateway](gateway-vpn.md), at the name `grafana_name`.
- It sends nothing to the Internet and downloads nothing: its network policy only opens the two
  sources, the accounts and the DNS. Its own measures are off: anyone who reaches its port could read them.

Not in mutual TLS: Grafana serves HTTPS and asks for the password, not for a certificate.

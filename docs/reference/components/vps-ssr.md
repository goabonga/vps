# vps-ssr

The page of the application, behind the public gateway, and the server that renders it.

<!-- BEGIN component vps-ssr -->

|  |  |
| --- | --- |
| Runs | vps-ssr `0.2.1` |
| Waits for | [`vps`](vps.md), [`gateway`](gateway.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it is removed |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/certificate.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/release.yaml), [`route.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/route.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/vps-ssr/source.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `ssr_api_url` | `https://api.vps.test` | `https://api.goabonga.com` |
| `ssr_name` | `vps.test` | `goabonga.com` |
| `ssr_redirected_name` | `www.vps.test` | `www.goabonga.com` |

<!-- END -->

The name `ssr_redirected_name` only leads to `ssr_name`: the page has one origin, the one that the
api accepts.

- `ssr_api_url` is where the browser finds the api. The page can call nothing else, and
  `api_cors_origins` of [vps-api](vps-api.md) must name the address of the page. Without both, the
  page shows the api as unavailable.
- Both names must be in `gateway_names` of the [gateway](gateway.md).

Its certificate, its upgrades and what is not in mutual TLS are as for [vps-api](vps-api.md).

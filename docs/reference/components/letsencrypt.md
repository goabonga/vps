# letsencrypt

The issuers of the certificates that browsers trust.

<!-- BEGIN component letsencrypt -->

|  |  |
| --- | --- |
| Runs | none of its own |
| Waits for | [`gateway`](gateway.md) |
| When its files go away | it is removed |
| Files | [`issuers.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/letsencrypt/issuers.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/letsencrypt/policies.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `letsencrypt_production_server` | `https://acme-staging-v02.api.letsencrypt.org/directory` | `https://acme-v02.api.letsencrypt.org/directory` |
| `letsencrypt_staging_server` | `https://acme-staging-v02.api.letsencrypt.org/directory` | `https://acme-staging-v02.api.letsencrypt.org/directory` |

<!-- END -->

Let's Encrypt checks a name by asking a page on the port 80, through the public gateway
(HTTP-01). It needs no access to the DNS provider: the owner creates the records once, and they
must all point at the server.

- cert-manager first asks for the page itself, and only then calls Let's Encrypt. So a missing
  record does not use up the limits of Let's Encrypt.
- `letsencrypt-staging` is its test service, with higher limits. Browsers refuse its certificates.
  To try with it, set `gateway_issuer` in the file `gateway.yaml` of the environment.
- `letsencrypt-vpn` only signs the public name of the [gateway of the VPN](gateway-vpn.md).
- The accounts have no email address: **Let's Encrypt sends no warning before a certificate
  expires.** The alert `CertificateNotRenewed` of [prometheus](prometheus.md) does this work.

The tests use Pebble, the test server of Let's Encrypt.

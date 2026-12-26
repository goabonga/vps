# step-ca

The internal authority: it signs the certificates that the services prove themselves with, for 24 hours at most.

<!-- BEGIN component step-ca -->

|  |  |
| --- | --- |
| Runs | step-ca `0.31.0` |
| Waits for | [`cilium`](cilium.md) |
| When its files go away | it stays in the cluster |
| Files | [`config/ca.json`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/config/ca.json), [`config/device.tpl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/config/device.tpl), [`config/service.tpl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/config/service.tpl), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-ca/release.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `step_ca_devices` | `vpn.dev.goabonga.com` | `vpn.goabonga.com` |
| `step_ca_pages` | `["grafana.dev.goabonga.com"]` | `["grafana.goabonga.com"]` |
| `step_ca_root` | read in the cluster | set |

<!-- END -->

Each environment has its own root. **The key of the root never enters the cluster nor Git**: it
stays on the computer of the owner. step-ca only holds an intermediate, which can only sign the
names of the cluster and of `goabonga.com`.

| Who asks | How it proves itself | Names it can get |
| --- | --- | --- |
| `services` | a key that only the namespace `cert-manager` has | `<service>.<namespace>.svc`, in the namespaces that `config/ca.json` lists |
| `services` | the same key | the exact ones of `step_ca_pages`, to serve only: the pages of the [gateway of the VPN](gateway-vpn.md) |
| `devices` | ACME: it answers under this name | the ones under `step_ca_devices`, to serve only: not to call a service |

The common name of a certificate must be one of its DNS names: Redis and PostgreSQL know their
callers by it.

- Only [step-issuer](step-issuer.md) reaches step-ca today. **No device does yet**, although
  `devices` is ready.
- step-ca does not ask its callers for a certificate, since they come to get one.
- It is not measured: it can only serve its measures in clear, and they only count what it signs.
  cert-manager tells which certificate is not ready.
- Without the Secrets that `scripts/step-ca.py` makes, step-ca does not start, and neither does
  anything that waits for it.

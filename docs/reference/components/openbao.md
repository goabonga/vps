# openbao

The secrets of the applications, each one read with the certificate of its application.

<!-- BEGIN component openbao -->

|  |  |
| --- | --- |
| Runs | openbao `2.7.4` |
| Waits for | [`step-issuer`](step-issuer.md) |
| When its files go away | it stays in the cluster |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/certificate.yaml), [`config/admin.hcl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/config/admin.hcl), [`config/applications`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/config/applications), [`config/configure.sh`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/config/configure.sh), [`config/server.hcl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/config/server.hcl), [`config/snapshot.hcl`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/config/snapshot.hcl), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openbao/release.yaml) |

| Setting | development | production |
| --- | --- | --- |
| `openbao_replicas` | `1` | `1` |

<!-- END -->

OpenBao answers only to a certificate of the internal authority. The certificate of
`<service>.<namespace>.svc` reads `kv/<namespace>/<service>/*`, and nothing else.

- **`config/applications` lists the applications.** A change there gives or takes back the access,
  and restarts OpenBao for a few seconds. Today it has the two backups, for their access to the buckets,
  [alertmanager](alertmanager.md), for the settings of its emails, and [vps-auth](vps-auth.md), for its key, its emails and the
  secrets of its applications, one of which is [grafana](grafana.md).
- **The certificate of `backup.openbao.svc` also takes snapshots**, which are encrypted with `seal.key`, and does
  nothing else: see [openbao-backup](openbao-backup.md).
- **There is no root token, no password and no user interface.** The pod manages OpenBao with its
  own certificate. So whoever may run a command in the namespace `openbao`, or get a certificate
  there, has its rights.
- **It unlocks itself** when it starts, with the key of the Secret `openbao-seal`.
- The pod may write the secrets of the applications, but not read them.
- A renewed certificate is used within 2 minutes, without a restart.
- The standard output has the audit log, with the values hashed.

Not in mutual TLS: the kubelet opens a connection to the port, to know that OpenBao is alive.

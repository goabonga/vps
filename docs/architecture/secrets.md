# Secrets

No secret is in Git, not even encrypted. Where each kind lives:

| Secret | Where | Made by |
| --- | --- | --- |
| Credentials of OVHcloud and of the states | `infra/.env`, on the owner's computer | `infra/scripts/bootstrap.sh` |
| Credentials of the pipelines | the GitHub environments | `infra/scripts/push-secrets.sh`, and by hand |
| Keys of the internal authority | the computer (root) and the cluster (intermediate) | `scripts/step-ca.py` |
| Keys of OpenBao | the computer, and one in the cluster | `scripts/openbao.py` |
| Key of the copies of PostgreSQL | the computer only | `scripts/backup.py` |
| Keys of the VPN | the server only | the `openvpn` role |
| Certificates of the services | the cluster | cert-manager |
| Secrets of the applications | OpenBao | `scripts/openbao.py put`, `make` for a key that nobody sees, or `share` for a secret of two applications |

## The secrets of an application

```mermaid
flowchart LR
  owner["owner"] -- "openbao.py put" --> bao["OpenBao<br>kv/vps/api/..."]
  eso["External Secrets"] -- "with the certificate<br>of api.vps.svc" --> bao
  eso -- "copies" --> secret["Secret of the namespace vps"]
  secret --> pod["pod of the api"]
```

An application can only read what is under its own name: OpenBao compares the path with the certificate.
External Secrets has no access of its own. It uses the certificate of the application each time.

The list `components/openbao/config/applications` only has
the two [backups](../operations/backup.md), whose access to the buckets comes this way,
[Alertmanager](../reference/components/alertmanager.md), for the settings of its emails, and
[the accounts](../reference/components/vps-auth.md), for their key and their emails.

## Who can read everything

It is better to know where the trust is:

- whoever may run a command in the namespace `openbao`, or get a certificate there, manages OpenBao;
- the controller of External Secrets may read and write the Secrets of every namespace;
- the state of the bootstrap, in the private bucket, holds the credentials of every pipeline. Only the
  credentials of the owner's computer can read it;
- the certificate of `backup.postgresql.svc`, in the namespace `postgresql`, reads the whole database;
- the plans of a deployment may show what is on the server. They are in the same bucket, never in a
  pull request, and are deleted after 7 days.

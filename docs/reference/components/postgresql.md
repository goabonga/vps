# postgresql

The databases of the application and of the accounts, one instance.

<!-- BEGIN component postgresql -->

|  |  |
| --- | --- |
| Runs | postgresql `18.7-minimal-trixie` |
| Waits for | [`cloudnative-pg`](cloudnative-pg.md), [`step-issuer`](step-issuer.md) |
| When its files go away | it stays in the cluster |
| Files | [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql/certificate.yaml), [`cluster.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql/cluster.yaml), [`databases.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql/databases.yaml), [`policies.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/postgresql/policies.yaml) |

<!-- END -->

`postgresql.postgresql.svc:5432` has two databases: `vps`, whose owner is the role `vps`, and `auth`, whose owner is
the role `auth`. No role enters the database of the other.

- **Only TLS, only certificates.** PostgreSQL reads the common name of the certificate of a client,
  and `pg_ident` maps it to the role. `api.vps.svc`, `bdd.vps.svc` and
  `run.vps.svc` get the role `vps`, and `auth.auth.svc` the role `auth`.
- **No password opens it.** The operator still makes one for the owner, in the Secret
  `postgresql-app`: PostgreSQL refuses it.
- The superuser only works from inside of the pod:

    ```sh
    kubectl -n postgresql exec -it postgresql-1 -c postgres -- psql vps
    ```

- Renewed certificates are read without a restart.
- [vps-bdd](vps-bdd.md) changes its tables, and [vps-api](vps-api.md) reads and writes in it. The worker
  may, but does not use it yet.
- It serves its measures in clear on the port 9187 of its pod: they only hold counts, and the network only
  lets [alloy](alloy.md) in.
- `backup.postgresql.svc` gets the role `backup`, which reads everything and writes nothing: see
  [postgresql-backup](postgresql-backup.md).
- [vps-auth](vps-auth.md) changes the tables of `auth` when it starts.
- **It accepts 30 connections, for everybody**: each one costs memory. Count them again before you add a program:

    | Who | At most |
    | --- | --- |
    | the api, with two pods during its update | 10 |
    | the migrations of the api | 1 |
    | the backup, by the limit of its role | 5 |
    | the accounts, by the limit of their role | 8 |
    | the superuser, reserved | 3 |
    | **in all** | **27** |

- **Deleting the object `Cluster` by hand deletes the data.**

Not in mutual TLS: the API server calls the webhook of the operator, which has a certificate but
asks for none, and the kubelet probes the pods.

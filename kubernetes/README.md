# kubernetes
| version 0.6.2

What runs in the k3s cluster of each environment. Flux reads this directory from Git,
applies it, and undoes what somebody changes by hand in the cluster.

## Layout

```
components/<name>/kustomization.yaml    # the files of a component
components/<name>/source.yaml           # what is downloaded, and its version
components/<name>/release.yaml          # how it is installed
environments/<env>/kustomization.yaml   # what runs in an environment
environments/<env>/<name>.yaml          # one component, what it waits for, its settings
environments/<env>/CHANGELOG.md         # what each deployment brought, written by multicz
CHANGELOG.md                            # written by multicz
```

| Component | Description |
| --- | --- |
| `flux` | Flux itself: the controllers that read Git and OCI repositories, apply files and install Helm charts |
| `gateway-api` | the standard definitions of the Gateway API, at the release that Cilium supports |
| `cilium` | the network of the cluster, its network policies, its load balancers and its gateways |
| `cert-manager` | certificates: cert-manager asks for them and renews them, approver-policy refuses the ones that no policy allows, trust-manager copies the authorities to trust into the namespaces |
| `gateway` | the entrance from the Internet, at the address of the server, with its certificate |
| `letsencrypt` | the issuers of the certificates that browsers trust |
| `step-ca` | the internal authority: it signs the certificates that the services prove themselves with, for 24 hours at most |
| `step-issuer-definitions` | the definitions of the issuers of step-issuer |
| `step-issuer` | the issuer `internal`: it has step-ca sign the requests of cert-manager, for each namespace its own names |
| `redis` | the queue of the worker of the application |
| `cloudnative-pg` | the operator that runs PostgreSQL, limited to the namespace `postgresql` |
| `postgresql` | the database of the application, one instance |
| `openbao` | the secrets of the applications, each one read with the certificate of its application |
| `external-secrets` | copies the secrets of an application from OpenBao into its namespace |
| `monitoring` | the namespace of what measures the server and keeps its logs, closed by default |
| `prometheus` | the measures and the alert rules, with kube-state-metrics for the state of Flux |
| `loki` | the logs of the cluster, kept for 14 days |
| `alloy` | what collects the logs and the measures of the server and of every service |
| `grafana` | the pages that show the measures and the logs |
| `vps` | the namespace of the application, closed by default, whose routes may use the public gateway |
| `vps-bdd` | the migrations of the database, that run before the api |
| `vps-api` | the api of the application, behind the public gateway |
| `vps-ssr` | the page of the application, behind the public gateway, and the server that renders it |
| `vps-run` | the worker of the application, which takes its tasks from the queue |

## From main to a cluster

- **development** follows `main`: a merged change is applied at once.
- **production** follows the branch `kubernetes/production`. A release that changes what it
  runs opens a pull request into this branch, which shows the difference. Once merged and
  approved, the pipeline moves the branch to the release, waits for Flux, and records the
  deployment (see "What runs in the clusters" in the [README](../README.md)).

To see what Flux applies in an environment, without a cluster:

```sh
uv run scripts/kubernetes-render.py HEAD production
```

## Who installs what

Flux cannot start in a cluster without a network, nor install itself. In a new cluster,
the `cilium` and `flux` roles do it, with the digests and the values of this
directory: the inventory of each environment reads them here. Flux then takes over what
the roles installed, without a restart of Cilium, and the roles never change it again.

A component that the cluster cannot run without has `prune: false`: it stays in the
cluster when its files are removed from here.

## The public gateway

The Gateway `public`, in the namespace `gateway`, listens on the ports 80 and 443 of the
server. The port 80 only redirects to HTTPS, and answers the challenges of the authority.

To publish a service:

1. Give its namespace the label `public-gateway: allowed`. The routes of the other ones are
   refused.
2. Add an `HTTPRoute` with its host names, and `parentRefs: [{name: public, namespace: gateway}]`.
3. Let the gateway in: a `CiliumNetworkPolicy` that allows the entity `ingress`.
4. Add a `BackendTLSPolicy` with the name of the service, `<service>.<namespace>.svc`, and the
   ConfigMap `internal-ca`. The gateway then calls it in TLS, and answers 503 when its
   certificate has another name or another authority. `components/vps-api/route.yaml` is an
   example.

This call is not in mutual TLS: the gateway of Cilium 1.20 has no certificate to show. The
network policy is what proves that the gateway calls: it must let nothing else in.

The names of the certificate are the variable `gateway_names` of the environment.

### Let's Encrypt

Let's Encrypt checks each name by asking a page on the port 80. It needs no access to the DNS
provider: the owner only creates the records, once, and they must all point at the server.

- Until then, the certificate waits and HTTPS does not answer. The rest of the deployment goes
  on. cert-manager asks for the page itself first, and does not ask Let's Encrypt to check a
  name before this works: a missing record does not use up its limits.
- To try with its test service, which has higher limits, set `gateway_issuer` to
  `letsencrypt-staging`. Browsers refuse its certificates.
- The accounts have no email address. Let's Encrypt sends no warning before a certificate
  expires.

In development, no name is public: the certificate is self-signed. `tests/gateway` runs the
same steps as production with Pebble, the test server of Let's Encrypt.

## The internal authority

Each environment has its own root. Its key never enters the cluster nor Git: step-ca only
holds an intermediate, which can only sign the names of the cluster and of `goabonga.com`.
Before an environment runs `step-ca`, make its authority once, from the computer that keeps
the root. It needs the [command of Smallstep](https://smallstep.com/docs/step-cli/installation):

```sh
KUBECTL="ssh <host> sudo k3s kubectl" scripts/step-ca.py init <env>
```

It asks for a password for the root key, puts the Secrets of step-ca in the cluster, and
prints two public settings: put `step_ca_root` in `environments/<env>/step-ca.yaml`, and both
in `step-issuer.yaml`. Until then step-ca does not start, and the deployment of an environment
that lists it fails. Run again, the script changes nothing.

- **Back up** `~/.local/share/goabonga-vps/step-ca/<env>/` and its password. In a new
  cluster, `init` makes a new intermediate from this root, and nothing else has to trust
  something new.
- **Every two years**, before the intermediate expires, sign another one:
  `scripts/step-ca.py renew <env>`.

| Who asks | How it proves itself | Names it can get |
| --- | --- | --- |
| `services` | a key that only the namespace `cert-manager` has | `<service>.<namespace>.svc`, in the namespaces that `config/ca.json` lists |
| `devices` | ACME: it answers under this name | the ones under `step_ca_devices`, to serve only: not to call a service |

The common name of a certificate must be one of its DNS names, for both: Redis and PostgreSQL
know their callers by it.

No device reaches step-ca yet: only step-issuer does. step-ca does not ask its callers for a
certificate, since they come to get one: they prove themselves as above.

### The certificate of a service

The Flux Kustomization of the service has `step-issuer` in its `dependsOn`: the issuer then
works, and the root is in the ConfigMap `internal-ca`, key `ca.crt`, of every namespace.

```yaml
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: <service>
  namespace: <namespace>
spec:
  secretName: <service>-tls
  duration: 24h
  renewBefore: 8h
  commonName: <service>.<namespace>.svc
  dnsNames:
    - <service>.<namespace>.svc
    - <service>.<namespace>.svc.cluster.local
  usages:
    - server auth
    - client auth
  privateKey:
    algorithm: ECDSA
    size: 256
    rotationPolicy: Always
  issuerRef:
    group: certmanager.step.sm
    kind: StepClusterIssuer
    name: internal
```

The secret holds `tls.crt`, `tls.key` and the root in `ca.crt`. The service must read them
again when they change, every 16 hours. In a test, `run_components("<service>")` makes the
authority when the service needs it: there is nothing to add.

### Which certificates are signed

cert-manager signs nothing by itself: approver-policy only approves what a
`CertificateRequestPolicy` allows, and only for the requests that cert-manager writes. A
request that a policy refuses is denied, one that no policy covers waits. `kubectl describe
certificaterequest` says why.

- `internal`: only `<service>.<namespace>.svc`, in the namespace that asks, and what the
  example above has. A namespace cannot get the name of the service of another one.
- `gateway`: the names of the public gateway, from the issuer of the environment.
- `trust-manager-policy`: the certificate of trust-manager.

An `Issuer` that a namespace makes for itself is not covered: a component that needs another
issuer brings its policy.
## OpenBao

OpenBao answers only to a certificate of the internal authority, and gives a secret only to
the application it belongs to: the certificate of `<service>.<namespace>.svc` reads
`kv/<namespace>/<service>/*`, and nothing else. Its common name must be this name too.
`components/openbao/config/applications` lists the applications: a change there gives or
takes back the access, and restarts OpenBao for a few seconds.

There is no root token, no password and no user interface. Its pod manages it with its own
certificate: whoever may run a command in the namespace `openbao`, or issue a certificate
there, has its rights.

Once per environment, after its internal authority, make its keys on your computer:

```sh
export KUBECTL="ssh <host> sudo k3s kubectl"
scripts/openbao.py init <env>   # then set openbao_replicas to "1" in the environment
scripts/openbao.py init <env>   # again once OpenBao runs, for the recovery key
```

They are in `~/.local/share/goabonga-vps/openbao/<env>/`, not encrypted: keep a copy out of
the server. `seal.key` unlocks OpenBao when it starts, and the cluster has it in a Secret.
Without it, the data and its backups are lost. `recovery.key` gives a root token back to who
lost access.

To write a secret, which is asked for and never shown:

```sh
scripts/openbao.py put <namespace>/<service> <name>
```

A renewed certificate is used within 2 minutes, without a restart. One call has no
certificate: the kubelet opens a connection to the port, to know that OpenBao is alive.
Alloy reads the measures with its certificate, without any right on the secrets. The
standard output has the audit log, with the values hashed: the kubelet limits its size.

## The queue

`redis.redis.svc:6379` only speaks TLS, and only to who shows a certificate of the internal
authority. The common name of this certificate is the user of Redis: `run.vps.svc` for the
worker. There is no password. Another name can do nothing, and the network only lets the pods
of the worker in.

- To let another service in, add its user to `config/redis.conf` and its pods to
  `network.yaml`.
- The worker cannot empty, stop or change Redis.
- Each change is written on the volume every second. When its 64 MB are full, a new task is
  refused with an error: none is dropped.
- Redis only reads its certificate when it is told to: its liveness probe does so every 30
  seconds. The connections that are open stay open.
- The probes run in the container with the certificate of Redis itself. Nothing talks to
  Redis without mutual TLS.

## The database

`postgresql.postgresql.svc:5432` has one database, `vps`, whose owner is the role `vps`.

- **Only TLS, only certificates.** A client gives a certificate of the internal authority.
  PostgreSQL reads its common name, that `pg_ident` maps to the role: `api.vps.svc`,
  `bdd.vps.svc` and `run.vps.svc`. A new client is added to `pg_ident` in `components/postgresql/cluster.yaml`, and
  to the network policy in `policies.yaml`.
- **No password opens it.** The operator still makes one for the owner, in the secret
  `postgresql-app`: PostgreSQL refuses it. The superuser only works from inside of the pod:

  ```sh
  kubectl -n postgresql exec -it postgresql-1 -c postgres -- psql vps
  ```

- **Renewed certificates** are read without a restart. A connection that is open stays open.
- **What has no mutual TLS:** the API server calls the webhook of the operator, which has a
  certificate but asks for none, and the kubelet probes the pods. The operator reads the state
  of the database over TLS, and both know the certificate of the other.
- **There is no backup yet.** The data is on the disk of the server, and nowhere else. The
  operator can send backups and the log of the changes to a bucket.

The components `cloudnative-pg` and `postgresql` stay when their files go away. Deleting the
`Cluster` object by hand deletes the data.

### Migrations

`vps-bdd` creates and changes the tables, with a job for each release of its chart. The api
waits for it (`dependsOn`).

- When a migration fails, the database stays as it was, the release fails and the api is not
  touched: the previous one still runs. The job stays, with its logs:

  ```sh
  kubectl -n vps logs job/vps-bdd
  ```

- It is not tried again until a commit changes `components/vps-bdd/`. Repair the migration, then
  deploy the release that holds it. A failure of something else, such as PostgreSQL, needs no
  new release, but a commit that changes a value, such as `backoffLimit`, in
  `components/vps-bdd/release.yaml`.
- To deploy a release, change the tag and the digest of its chart together in
  `components/vps-bdd/source.yaml`, with the ones of the api that needs its tables.
- A previous release cannot be deployed again once a newer one changed the tables: its image
  does not know them. Only go forward.

## External Secrets

An application that `components/openbao/config/applications` lists, and that has its
certificate `<service>-tls`, asks for its secrets with two objects in its namespace. The store
connects to OpenBao with this certificate, so it only reads `kv/<namespace>/<service>/`:

```yaml
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata:
  name: <service>
  namespace: <namespace>
spec:
  provider:
    vault:
      server: https://openbao.openbao.svc:8200
      path: kv
      version: v2
      caProvider:
        type: ConfigMap
        name: internal-ca
        key: ca.crt
      auth:
        cert:
          vaultRole: <service>.<namespace>
          clientCert:
            name: <service>-tls
            key: tls.crt
          secretRef:
            name: <service>-tls
            key: tls.key
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: <service>
  namespace: <namespace>
spec:
  refreshInterval: 5m
  secretStoreRef:
    kind: SecretStore
    name: <service>
  data:
    - secretKey: <key of the Secret "<service>">
      remoteRef:
        key: <namespace>/<service>/<name>
        property: value
```

A new value is copied within the interval, and a renewed certificate is used at the next
one, without a restart. When OpenBao does not answer, what is already copied stays.

The controller may read and write the Secrets of every namespace: this is its work, and the
rights of Kubernetes cannot narrow it. It has no certificate of its own, so it reads nothing
in OpenBao for itself, and the network only lets it reach OpenBao and the API server.
Two calls are not in mutual TLS: the probes of the kubelet, and the ones of the API server to
the webhook, in TLS without a certificate of the caller. The metrics are in clear, so nothing
can reach them.

## Measures and alerts

Prometheus stores the measures, answers questions about them and watches the rules of
`components/prometheus/files/rules.yaml`. **It scrapes nothing**: alloy collects every
measure, those of Prometheus and of kube-state-metrics included, and writes them to
`https://prometheus.monitoring.svc:9090/api/v1/write`.

- It keeps 15 days of measures, or 2 GB: the first limit that is reached counts. Its volume
  stays when the component is removed.
- It only answers to a certificate of the internal authority with the name of alloy or of
  grafana. Each of them may both read and write: Prometheus cannot tell the two apart.
- kube-state-metrics (`https://kube-state-metrics.monitoring.svc:8443/metrics`) says whether
  each object of Flux is ready, and nothing else. It only answers to alloy.
- **Nothing sends the alerts yet**: they are only seen in Prometheus and in Grafana.

| Alert | When |
| --- | --- |
| `MeasuresMissing` | nothing measures the server for 10 minutes |
| `DiskAlmostFull` | less than 15% of a disk is left for 15 minutes |
| `MemoryAlmostFull` | less than 10% of the memory is left for 10 minutes |
| `CertificateNotRenewed` | a certificate should have been renewed two hours ago |
| `FluxNotReady` | an object of Flux is not ready for 20 minutes |

Two calls have no certificate: the kubelet only checks that a port is open, and
kube-state-metrics shows its token, not a certificate, to the API of Kubernetes. To ask a
question by hand, with the certificate of Prometheus itself:

```sh
kubectl -n monitoring exec prometheus-0 -- promtool query instant \
  --http.config.file=/etc/prometheus/probe.yaml https://localhost:9090 'ALERTS'
```

## Loki

`loki.monitoring.svc:3100` is one process with its data in files, on a volume of the server.

- Only a client with the certificate of `alloy.monitoring.svc` or `grafana.monitoring.svc` can
  call it: Loki cannot check a name, so a ghostunnel sidecar does it. Both can read and write.
- The compactor deletes what is older than `retention_period`, about two hours later. The size
  of the volume is not enforced by k3s: Loki refuses more than 1 MB of logs per second instead.
- Alloy reads its measures on the same port, with the same certificate.
- Not in mutual TLS: the probes of the kubelet, which has no certificate. They read the state
  of the sidecar on a port that no service nor network policy opens.
- To upgrade it, change the tag and the digest of its image together. Change the format of its
  data by a new entry in `schema_config`, never by editing one that has data.

## Alloy

One Alloy collects everything, and sends the logs to Loki and the measures to Prometheus with
the certificate of `alloy.monitoring.svc`. It reads a renewed certificate without a restart,
and tells nothing to its vendor.

It runs without root nor any privilege. What it can read:

| What | How | Why |
| --- | --- | --- |
| `/var/log/journal` of the server, read-only | a volume, with the group `adm` | the logs of the system and of k3s |
| the logs of every pod | the API of Kubernetes | their files can only be read by root |
| the list of the pods and of the services | the API of Kubernetes | to find what to collect |
| the measures of the kubelet and of the containers | the kubelet, port 10250 | memory, processor and network of each container |
| the processor, the memory and the disk of the server | `/proc` and `/sys` of its own container | they show the whole server |

Ubuntu makes `/var/log/journal` when it is installed, and only then keeps its journal on the
disk. If a server does not have it, Kubernetes makes it empty, and the logs of the system
arrive once the server has restarted: `ls /var/log/journal` must show a directory.

**It can read the logs of every pod**: a service must never write a secret in its logs.

To have the measures of a service collected, every 60 seconds:

1. Serve them in mutual TLS, and accept the name `alloy.monitoring.svc`.
2. Let the pods `app.kubernetes.io/name: alloy` of the namespace `monitoring` in, in its
   network policy.
3. Annotate its Service with `prometheus.io/scrape: "true"` and `prometheus.io/scheme: https`.
   `prometheus.io/port` and `prometheus.io/path` are only needed when they are not the port of
   the Service and `/metrics`.

`components/alloy/files/config.alloy` only keeps the series that a dashboard or an alert can
use. A measure of the server, of Kubernetes, of Flux, of cert-manager, of Cilium, of Loki or
of Prometheus that is missing must be added to its list there.

step-ca is not measured: it can only serve its measures in clear, and they only count the
certificates that it signs or refuses. cert-manager tells which certificate is not ready, and
approver-policy which requests it denies.

Nothing is lost while Loki or Prometheus is away: the logs wait in their files, the measures on
the volume of Alloy, for about two hours. The last lines that Alloy read can be lost when it
stops while Loki is away too.

Not in mutual TLS:

- the API of Kubernetes and the kubelet: Alloy checks their certificate and shows a token;
- Flux (8080), Cilium (9962 to 9964), and cert-manager, approver-policy and trust-manager
  (9402): they serve their measures in clear, and cannot ask for a certificate;
- its own port 12345, for the probes of the kubelet. No network policy opens it.

## Grafana

Everything comes from `components/grafana/`: the settings, the two sources and the
dashboards of the node, the cluster, Flux, the certificates and the logs. **A change made in
its pages is refused or lost**: export a dashboard, then add its file to `dashboards/` and to
the `kustomization.yaml`.

Nothing outside of the cluster reaches it yet. To open it, with the access to the cluster:

```sh
kubectl -n monitoring exec deployment/grafana -c grafana -- \
  cat /run/secrets/grafana/admin-password; echo
kubectl -n monitoring port-forward service/grafana 3000
```

Then log in as `admin` on <https://localhost:3000>. The browser warns about the certificate,
which has the name `grafana.monitoring.svc` and comes from the internal authority.

- The password is made when the pod starts and lives in its memory: no Secret holds it, and a
  new pod has a new one. The sessions and the preferences go away with the pod too: there is
  no volume.
- Grafana reads the certificate of a source at its start only. Two ghostunnel sidecars
  call Prometheus and Loki in its place, read a renewed certificate every minute, and check
  the name of the server.
- Not in mutual TLS: Grafana serves HTTPS and asks for the password, not for a certificate.
  The kubelet calls `/api/health`, which needs no login.
- Its own measures are off: anyone who reaches its port could read them without a login.
- It sends nothing to the Internet and downloads nothing: its network policy only opens the two
  sources and the DNS.

## The api

`api.goabonga.com` in production, `api.vps.test` in development. The gateway is the only one
that reaches it, in TLS: neither the other pods of its namespace nor the ones of another can.

- `api_cors_origins`, in `environments/<env>/vps-api.yaml`, lists the pages that may call it
  from a browser.
- A ghostunnel sidecar holds its certificate, and serves a renewed one within a few minutes,
  without a restart. The api itself only listens inside its pod.
- It reaches PostgreSQL with the same certificate. While the database is away, the api is not
  ready (`/api/ready`), but it is not restarted. The gateway still calls the only pod there is:
  what needs no database answers, the rest is an error.
- Not in mutual TLS: the call of the gateway, as above, and the probes of the kubelet, which
  read the state of the sidecar on a port that no service nor network policy opens.
- To deploy a release, change the tag and the digest of its chart together in
  `components/vps-api/source.yaml`: the chart deploys the image of the same release.

## The page

`goabonga.com` in production, `vps.test` in development. `www.` in front of either only leads
there: the page has one origin, the one that the api accepts. The ssr renders it, and the
gateway is the only one that reaches the ssr, in TLS, as for the api.

- `ssr_api_url`, in `environments/<env>/vps-ssr.yaml`, is where the browser finds the api. The
  page can call nothing else, and `api_cors_origins`, in `vps-api.yaml`, must name its
  address: without both, it shows the api as unavailable.
- `ssr_name` and `ssr_redirected_name` must be in `gateway_names`, in `gateway.yaml`.
- Its certificate, and what is not in mutual TLS, are as for the api.

## The worker

It takes its tasks from Redis, and puts their results there. Nothing calls it: it listens on no
port. It only reaches the DNS of the cluster and Redis, not the database nor the Internet: a
task that needs more adds it to `ciliumNetworkPolicy.egress` in `components/vps-run/release.yaml`,
which replaces the rule of Redis too.

- It shows the certificate of `run.vps.svc` to Redis, and checks the one of Redis. A renewed
  certificate is used at the next connection, without a restart. A connection that is open
  stays open.
- While Redis is away, it is not ready but is not restarted: it connects again by itself.
- Not in mutual TLS: only the DNS. The probes of the kubelet run a command in its container.
- To deploy a release, change the tag and the digest of its chart together in
  `components/vps-run/source.yaml`: the chart deploys the image of the same release.

## Upgrading a component

Change `tag` and `digest` (`commit` for a source in Git) together in its `source.yaml`:
the digest is what gets installed, and a test checks that it is the one of the tag.

- **Cilium**: one minor version at a time, with the release of the Gateway API that it
  supports. When an upgrade fails, Flux goes back to the previous release.
- **cert-manager**, approver-policy, trust-manager: change the digests of the images in
  `release.yaml` too.
- **step-issuer**: its image is in `step-issuer/release.yaml`, its definitions in
  `step-issuer-definitions/source.yaml`.
- **Redis**: its image is in `release.yaml`. It restarts: the worker waits, then connects
  again.
- **external-secrets**: change the two digests of its image in `release.yaml` too.
- **Flux**: it upgrades itself. If it does not work anymore afterwards, put the previous
  version back here, then install it again with the role:

  ```sh
  uv run ansible-playbook -i inventories/<env> goabonga.vps.site -e flux_repair=true
  ```

## Adding a component

1. Create `components/<name>/`, with a version pinned by a digest or a commit.
2. Add `environments/<env>/<name>.yaml` to each environment that runs it, and list it in
   the `kustomization.yaml` of the environment. `dependsOn` names what must be ready first.
3. Test it in `tests/<name>/test_<name>.py`: `run_components("<name>")` applies it in a new
   cluster, with only what it waits for, and gives the repository that Flux follows. The ci
   finds the test by itself, and runs it on a runner of its own.

## Adding an environment to the pipeline

1. Create `environments/<env>/`, with every component it runs.
2. In `multicz.component.toml`, add its `kubernetes-<env>` component and exclude its changelog from
   the `kubernetes` one.
3. Add `kubernetes-<env>-apply.json` to `.github/environments/`: the pipeline deploys the
   environments that have this file. Run `scripts/apply-environments.sh`, then add its
   secrets.
4. Create the branch `kubernetes/<env>` at a release.

# Add to the project

Every change follows
[CONTRIBUTING.md](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md): small signed commits, with
the scope of what they touch, and a pull request. Try it in development first, and bring it to production
in its own commit.

## Add a role

The steps and their commits are in the section "Adding a role" of
[CONTRIBUTING.md](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md#adding-a-role). A role must
follow the rules that [the others](../reference/roles/index.md) share, above all: do nothing by
default, check the values before touching the host, work in check mode, and change nothing the second
time.

A role that could lock you out needs to undo itself. [ssh](../reference/roles/ssh.md) and
[firewall](../reference/roles/firewall.md) are the examples.

Its page is a new file of `docs/reference/roles/`, with its line in `zensical.toml`.

## Add a component to the cluster

1. Create `kubernetes/components/<name>/`, with a version pinned by a digest or a commit.
2. Add `kubernetes/environments/<env>/<name>.yaml` to each environment that runs it, and list it in the
   `kustomization.yaml` of the environment. `dependsOn` names what must be ready first. Set
   `prune: false` when it holds data, or when the cluster cannot live without it.
3. Close its namespace with a network policy, and open only what it needs.
4. Test it in `tests/<name>/test_<name>.py`: `run_components("<name>")` applies it in a new cluster, with
   only what it waits for. The ci finds the test by itself, and gives it a runner of its own.
5. The check `audit` looks at its rights and its settings. Fix what it finds, or say in `.trivyignore.yaml`
   why it stays.
6. Describe it in a new file of `docs/reference/components/`, with its line in `zensical.toml`.

A new namespace also needs its line in `kubernetes/components/step-ca/config/ca.json` before step-ca signs
certificates for its services.

## Give a certificate to a service

Put `step-issuer` in the `dependsOn` of the service: the issuer then works, and the root is in the
ConfigMap `internal-ca`, key `ca.crt`, of every namespace.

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

The Secret holds `tls.crt`, `tls.key` and the root in `ca.crt`. **The service must read them again when they
change, every 16 hours.** In a test, `run_components` makes the authority when the service needs it.

## Publish a service on the Internet

1. Create the DNS record, and add the name to `gateway_names` in
   `kubernetes/environments/<env>/gateway.yaml`.
2. Give the namespace the label `public-gateway: allowed`.
3. Add an `HTTPRoute` with the host names and `parentRefs: [{name: public, namespace: gateway}]`.
4. Let the gateway in, and nothing else: a `CiliumNetworkPolicy` that allows the entity `ingress`.
5. Add a `BackendTLSPolicy` with the name of the service, `<service>.<namespace>.svc`, and the ConfigMap
   `internal-ca`. The gateway then calls it in TLS, and answers 503 when its certificate has another name
   or another authority.

`kubernetes/components/vps-api/route.yaml` is an example.

## Offer a service to the VPN only

The same steps, with the [gateway of the VPN](../reference/components/gateway-vpn.md):

1. Choose a name under the domain of the root. Add it to `vpn_gateway_names` in
   `kubernetes/environments/<env>/gateway-vpn.yaml`, to `step_ca_pages` in `step-ca.yaml`, and to
   `step_issuer_pages` in `step-issuer.yaml`: step-ca restarts. It needs no DNS record:
   [external-dns](../reference/components/external-dns.md) gives it one in the VPN, once the route below exists.
2. Give the namespace the label `vpn-gateway: allowed`, and not the one of the public gateway.
3. Add an `HTTPRoute` with `parentRefs: [{name: vpn, namespace: gateway}]`, the network policy and the
   `BackendTLSPolicy`.

A network policy cannot tell the two gateways apart: the entity `ingress` is both. The label of the namespace is
what keeps a service out of the Internet.

`kubernetes/components/grafana/route.yaml` is an example.

## Give secrets to an application

1. Add the application to the list `kubernetes/components/openbao/config/applications`. OpenBao restarts
   for a few seconds.
2. Write the secret, which is asked for and never shown:

    ```sh
    export KUBECTL="ssh ubuntu@<server> sudo k3s kubectl"
    scripts/openbao.py put <namespace>/<service> <name>
    ```

3. Add two objects to its component. The store shows the certificate of the application, so it only
   reads `kv/<namespace>/<service>/`:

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

A new value is copied within the interval. The pod sees it in the way it reads its Secret.

## Let a service use Redis or PostgreSQL

- Redis: add its user to `kubernetes/components/redis/config/redis.conf`, named after the common name of its
  certificate, and its pods to `network.yaml`.
- PostgreSQL: add its common name to `pg_ident` in `kubernetes/components/postgresql/cluster.yaml`, and its
  pods to `policies.yaml`.
- Open the way out in its own network policy too. The api reaches PostgreSQL already.
  PostgreSQL knows the worker too: set `database.enabled` in its component, with its chart 0.2.0 or later.

## Have a service measured

Alloy reads the measures of a service every 60 seconds, once it has these three things:

1. Serve the measures in mutual TLS, and accept the name `alloy.monitoring.svc`.
2. In its network policy, let in the pods `app.kubernetes.io/name: alloy` of the namespace `monitoring`.
3. Annotate its Service with `prometheus.io/scrape: "true"` and `prometheus.io/scheme: https`.
   `prometheus.io/port` and `prometheus.io/path` are only needed when they are not the port of the Service
   and `/metrics`.

A program that cannot ask for a certificate is read in clear, by the port of its pod: add it to `clear` in
`kubernetes/components/alloy/files/config.alloy`, and let only Alloy in. PostgreSQL is an example.

## Add a dashboard

1. Write its file in the directory of its folder, `kubernetes/components/grafana/dashboards/<folder>/<uid>.json`:
   draw it in Grafana, then copy its JSON from the share menu. The uid is its address, so it never changes.
2. List it in `kubernetes/components/grafana/kustomization.yaml`, under the ConfigMap of the folder.
3. Give each panel a title, a unit, and a description that says what to conclude. Name the sources by their
   uid, `prometheus` or `loki`. Write a variable `$name`: the form with braces is for Flux, and a test refuses it.
4. Set `noValue` on a panel that is empty when all is well, such as a list of errors: it says what empty
   means. The tests refuse any other panel that shows nothing.
   A count that nothing made yet ends with `or vector(0)`, to say 0. A counter with labels only exists from its first
   event, which `increase()` does not see: the panels of Accounts add it.
5. Set its tag to the name of the folder: the page Overview lists it by its tag.
6. Check the files, without a cluster: `uv run pytest tests/grafana/test_dashboards.py`.

A measure that Alloy does not keep yet must be added to its list, in
`kubernetes/components/alloy/files/config.alloy`: each series costs memory. The ci runs the whole stack, then
fails when a panel asks for a measure that nothing collects.

A new folder needs three more things: its ConfigMap in `kustomization.yaml`, its volume in
`deployment.yaml`, and its provider in `dashboards.yaml`.

## Add a service to the application

A service of `application/` has the same files as the others: `src/`, `tests/`, `Dockerfile`, `charts/`. With
them, the check `application` tests it without a change of the workflows. It also needs:

- its own `multicz.component.toml`: its version, its chart, and how they are published;
- its place in `application/tests/compose.yaml`, to be tested with the other services;
- its scopes in CONTRIBUTING.md;
- its test components: run `scripts/test-components.py`;
- a component `kubernetes/components/vps-<service>/`, to run.

## Upgrade a component

A pipeline [proposes the new versions](updates.md#the-kubernetes-components), already tested. To do it by hand,
change the tag and the digest together: the digest, or the commit, is what is installed. They are in the
`source.yaml` of the component when Flux downloads something, and next to the name of the image in the other
files. A test checks that the ones of the `source.yaml` files agree with the registry.

| Component | Take care |
| --- | --- |
| `cilium` | one minor version at a time, with the release of `gateway-api` that it supports |
| `cert-manager` | change the digests of the images in `release.yaml` too, also for approver-policy and trust-manager |
| `external-secrets` | change the two digests of its image in `release.yaml` too |
| `cloudnative-pg` | change the digest of its image in `release.yaml` too |
| `step-issuer` | its definitions are in `step-issuer-definitions/source.yaml`: same version |
| `redis` | it restarts: the worker waits, then connects again |
| `loki` | change the format of its data with a new entry in `schema_config`, never in one that has data |
| `flux` | it upgrades itself. See [what to do](failures.md#flux-did-not-finish) if it does not work anymore |

A pipeline proposes the new releases of k3s and of Helm, which the roles pin:
[Updates](updates.md#the-programs-of-the-roles).
The steps are in [Update a component](../runbooks/update-component.md), and in [Update k3s](../runbooks/update-k3s.md).

## Add an environment

The three layers are independent: add only the ones that the environment needs.

**Ansible**

1. Create `inventories/<env>/`, with a `requirements.yml` that pins the collection: the pipelines only
   deploy the inventories that have this file.
2. Add its component `ansible-<env>` to `inventories/multicz.component.toml`, and its mirror to the
   component `collection` of `multicz.toml`.
3. Create the branch `ansible/<env>`, see [GitHub](../reference/github.md#branches).

**Terragrunt**

1. Create `infra/configs/<env>/config.yaml`, with the `ci_access` of its pipelines.
2. In `infra/multicz.component.toml`, add its component `terragrunt-<env>`.
3. Create the branch `terragrunt/<env>`, then the storage and the accesses with `ENV=<env>`, see
   [OVHcloud](ovhcloud.md).

**Kubernetes**

1. Create `kubernetes/environments/<env>/`, with every component it runs.
2. In `kubernetes/multicz.component.toml`, add its component `kubernetes-<env>`, and exclude its changelog
   from the component `kubernetes`.
3. Create the branch `kubernetes/<env>` at a release.

**For each**, add the files of its GitHub environments to `.github/environments/`, run
`scripts/apply-environments.sh`, then add their [secrets](../reference/github.md#secrets).

Only `production` was ever added: this is not verified for a second environment.

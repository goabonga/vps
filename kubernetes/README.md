# kubernetes
| version 0.2.0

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
| `cert-manager` | certificates: cert-manager asks for them and renews them, trust-manager copies the authorities to trust into the namespaces |
| `gateway` | the entrance from the Internet, at the address of the server, with its certificate |
| `letsencrypt` | the issuers of the certificates that browsers trust |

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
4. For TLS up to the service, add a `BackendTLSPolicy` with its name and a ConfigMap of its
   authority. Cilium 1.20 then checks the certificate of the service, but has none of its
   own to show: a service that asks its callers for one must take this call apart.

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

## Upgrading a component

Change `tag` and `digest` (`commit` for the Gateway API) together in its `source.yaml`:
the digest is what gets installed, and a test checks that it is the one of the tag.

- **Cilium**: one minor version at a time, with the release of the Gateway API that it
  supports. When an upgrade fails, Flux goes back to the previous release.
- **cert-manager**, trust-manager: change the digests of the images in `release.yaml` too.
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
2. In `multicz.toml`, add its `kubernetes-<env>` component and exclude its changelog from
   the `kubernetes` one.
3. Add `kubernetes-<env>-apply.json` to `.github/environments/`: the pipeline deploys the
   environments that have this file. Run `scripts/apply-environments.sh`, then add its
   secrets.
4. Create the branch `kubernetes/<env>` at a release.

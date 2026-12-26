# kubernetes
| version 0.12.0

What runs in the k3s cluster of each environment. Flux reads this directory from Git, applies
it, and undoes what somebody changes by hand in the cluster.

## Layout

```
components/<name>/kustomization.yaml    # the files of a component
components/<name>/source.yaml           # what Flux downloads for it, and its version
components/<name>/release.yaml          # how it is installed
environments/<env>/kustomization.yaml   # what runs in an environment
environments/<env>/<name>.yaml          # one component, what it waits for, its settings
environments/<env>/CHANGELOG.md         # what each deployment brought, written by multicz
CHANGELOG.md                            # written by multicz
```

A component only has the files that it needs: one without a `source.yaml` names its images, with their
versions, in its other files.

To see what Flux applies in an environment, without a cluster:

```sh
uv run scripts/kubernetes-render.py HEAD production
```

## Documentation

| Subject | Page |
| --- | --- |
| What each component does, its version, its settings, how it is protected | [Components](../docs/reference/components/index.md) |
| How they work together | [Architecture](../docs/architecture/index.md) |
| How a change reaches a cluster | [Deploy](../docs/operations/deploy.md) |
| Reach the cluster, open Grafana | [Daily commands](../docs/operations/daily.md) |
| Add or upgrade a component, publish a service, give it a certificate or secrets | [Add to the project](../docs/operations/extend.md) |
| The keys of the internal authority and of OpenBao | [Keys and certificates](../docs/operations/certificates.md) |

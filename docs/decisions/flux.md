# Flux, signed, without credentials

## Context

The roles install Cilium once and leave it alone. Something must then upgrade it, and run
everything else in the cluster.

## Choice

Flux reads the public repository, applies a directory, and refuses a commit that the key of the
pipelines did not sign. `flux bootstrap` is not used, since it needs a token that can write.
`kubernetes/` is the only place of the versions: the roles read them there for a new cluster.

## Consequences

- A manual change of the cluster is undone.
- Only a public repository can be followed.
- Ansible never upgrades what Flux took over. If Flux breaks itself, `flux_repair` installs it
  again.
- The notification controller is not installed, and must not be named: Flux waited for it at
  every change.

Pull requests: [#55](https://github.com/goabonga/vps/pull/55), [#58](https://github.com/goabonga/vps/pull/58).

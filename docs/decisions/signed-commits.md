# Only signed commits, signed again on main

## Context

A change must be traceable to a key. But the *Rebase and merge* of GitHub makes new commits,
without a signature.

## Choice

`main` and the branches of the deployments ask for signatures. After a merge, the first job of the
workflow `main` signs the new commits again with the key of the pipelines, and moves `main`. Flux
only accepts the commits signed by this key.

## Consequences

- The hashes of `main` change after a merge: pull again.
- A merge starts two runs: a short one that signs and stops before any test, then the one of the
  signed commits, which tests and releases. At first a separate workflow signed while the ci already
  ran, and that ci was cancelled.
- Nothing is released while `main` holds a commit without a signature, and the pipelines stop when
  they do not have the key.
- Nobody can deploy to the cluster with access to GitHub alone: the key is needed too.
- The key of the pipelines matters a lot, and changing it takes several steps.

Pull requests: [#10](https://github.com/goabonga/vps/pull/10), [#83](https://github.com/goabonga/vps/pull/83), [#91](https://github.com/goabonga/vps/pull/91).

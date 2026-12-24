# One credential per pipeline

## Context

At first the pipelines shared one credential of the bucket. A plan could then write the states,
and read the one that holds every credential.

## Choice

Each GitHub environment has its own, limited to the prefixes and to the actions that its
workflow needs. The credential of the owner stays on the owner's computer.

## Consequences

- The bootstrap is run by hand, with an administrator token of an hour, and the pipelines never
  run it.
- A change of these accesses takes two manual steps: apply the bootstrap, then push the secrets.

Pull requests: [#19](https://github.com/goabonga/vps/pull/19).

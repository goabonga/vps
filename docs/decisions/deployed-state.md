# Version what is deployed apart from the libraries

## Context

The roles, the modules and `kubernetes/` change more often than production. A single version
could not say both what exists and what runs.

## Choice

Two kinds of versions. The libraries (`collection`, `kubernetes`, `infra`, the modules, the
application) are released at each merge that changes them. The deployed states (`ansible-<env>`,
`terragrunt-<env>`, `kubernetes-<env>`) are only versioned after an apply that worked.

## Consequences

- The changelog of an environment says what was really shipped, and when.
- An apply is always recorded, even when it only brings a new release of the collection.
- The record of a deployment is pushed to `main` after each apply, so the applies run one at
  a time.

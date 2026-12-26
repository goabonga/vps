# Production follows a branch that a pipeline moves

## Context

Flux applies what it follows. If production followed `main`, each merge would be a deployment.

## Choice

Production follows `kubernetes/production`, which a pipeline moves to a release after a merge
and an approval. Development follows `main`. The plan compares the objects that Flux applies,
not the files.

## Consequences

- A release that changes nothing for production opens nothing.
- Between the merge and the approval nothing changes: Flux refuses the unsigned commit of
  GitHub.
- The pipeline needs SSH on the server to know what Flux did, since the API of the cluster is
  closed.
- The branch never goes back: a failure is repaired on `main`.

Pull requests: [#61](https://github.com/goabonga/vps/pull/61).

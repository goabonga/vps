# Plan, pull request, approval, apply

## Context

The repository is public and one person operates the server. A change must be read before it
reaches production, and the plans may show secrets.

## Choice

Each deployment is a pull request into a branch of the environment. The merge is only a go
signal: the apply takes the signed commits of `main`, and first checks that it would do what the
pull request showed. The full plans go to the private bucket, never to a pull request nor to a
log.

## Consequences

- Any way to merge works: the commits that GitHub makes are thrown away.
- When the server or `main` changed meanwhile, nothing is applied and a new pull request opens.
- A deployment pull request has one commit, whatever it brings: GitHub refuses to rebase more
  than 100, which blocked one of them once.
- Without the stored plan, after 7 days, there is nothing to compare: the plan must be made
  again.
- Ansible has no saved plan, so what is compared is a digest of its check mode.

Pull requests: [#22](https://github.com/goabonga/vps/pull/22), [#29](https://github.com/goabonga/vps/pull/29), [#61](https://github.com/goabonga/vps/pull/61), [#83](https://github.com/goabonga/vps/pull/83).

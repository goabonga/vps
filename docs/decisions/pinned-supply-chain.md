# Pin what runs next to the secrets

## Context

A program that takes the latest version at each run would give its authors access to the token
and to the key.

## Choice

Everything is locked: the Python tools with their hashes in `uv.lock`, the GitHub actions by
commit, the downloaded programs by SHA-256, the images and the charts by digest. The SSH key of
the server comes from a secret, never from a scan of the network.

In the other direction, the pipelines sign where the images that they publish come from, and what
they hold: anyone can [check it](../operations/deploy.md#check-where-an-image-comes-from).

## Consequences

- Two values change together at each upgrade: the tag, for the reader, and the digest, which is
  installed. A test compares them.
- Nothing updates by itself. For the Terraform providers, the components of `kubernetes/`, the images
  of the application and the programs of the roles, a pipeline [proposes the new versions](../operations/updates.md); the rest is followed by hand. The check `audit` fails when a locked package has a known
  vulnerability, even without a change here. It also runs every week.
- Trivy and gitleaks are downloaded as programs, and not used through an action: an attacker
  replaced the tags of the one of Trivy in March 2026.

Pull requests: [#6](https://github.com/goabonga/vps/pull/6), [#34](https://github.com/goabonga/vps/pull/34), [#35](https://github.com/goabonga/vps/pull/35), [#91](https://github.com/goabonga/vps/pull/91).

# Updates

Nothing that the project pins changes by itself. A pipeline looks for the new versions, tests them,
and opens an issue and a pull request for each one. It never merges, and never applies: a merged update
is a change of `main` like any other, and follows [the normal path](deploy.md).

## What to do with a proposal

| You want | Do this |
| --- | --- |
| to take it | read the issue: what changed, the notes of the authors, the result of the tests. Then merge the pull request, which closes the issue |
| to refuse this version | close the issue **as not planned**, or the pull request without merging it. The next version is proposed again |
| to correct something first | push to the branch of the pull request. The pipeline then leaves it alone, and only says so in its run |
| to leave the next versions to the pipeline again | delete this branch |
| to look now | start the workflow by hand |

- There is one issue and one pull request for each update. A new run, or a newer version, updates them.
  The pipeline finds them again with the first line of their text, which is hidden: leave it there.
- A **draft** is an update whose tests fail. The branch is there to correct what must follow, such as an
  argument that was renamed. When a later run passes, the draft becomes ready.
- An issue **without a pull request** is an update that could not be verified: there is nothing safe to commit.
- When there is nothing to update anymore, both are closed.
- To have a refused version after all, reopen the issue, and the pull request if it was closed.

A version must be public for some days before it is proposed, 7 by default. A version that is broken, or
published by someone who stole an account, is often withdrawn within this time. The summary of the run lists
the ones that wait. A security fix cannot always wait: start the workflow by hand with a smaller number.

## How it is safe

To test a new version is to run a program made by others. So the work is cut in three jobs:

| Job | Runs what was downloaded | Has secrets |
| --- | --- | --- |
| `find` | no | no |
| `test` | yes, in a sandbox | no |
| `publish` | no | `GH_PAT` and the GPG key |

`publish` believes no file of `test`. It makes the change again, compares it with the one that was tested,
and refuses everything but the expected lines in the expected files. What the tests found is only text for
the reader: a program could lie about itself. The checks of the pull request, and your review, come after.

The notes of a release are written by others. They are cut, shown as they are in a block of code, and cannot
mention someone, close an issue or hold a link.

## The Terraform providers

The workflow `provider-updates` runs every Wednesday. By hand:

```sh
gh workflow run provider-updates             # the versions of 7 days and more
gh workflow run provider-updates -f days=0   # now
```

It reads the `.terraform.lock.hcl` files of `infra/`, and the modules that their units use. A new unit, module
or provider is followed without any change. The registry is the one that the lock names.

- The lock of each unit that is behind goes to the same version, for the platforms that it already holds.
- The constraint of a module only changes when it refuses the new version.
- A **new major version** is a proposal of its own, next to the one of the current major version. Its title says it.

The tests check the signature and the checksums of the provider for every platform, then run the checks of
`infra/` with it: `tofu validate`, `tofu test`, the formatting and the tables of the modules. They also compare what
the old and the new provider say of the resources and data sources that the modules use: what is
gone, required or deprecated.

**They use no credential, so they do not know the real resources.** A provider does not say which change replaces a
server: the plan does. After the merge, `terragrunt-plan` opens the pull request of the deployment, with this plan
and its approval. `infra/bootstrap/` has no pipeline: plan it
[by hand](ovhcloud.md#run-terragrunt-by-hand).

To see what it would say from here, without any secret:

```sh
scripts/provider-updates.py find 7
```

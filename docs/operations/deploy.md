# Deploy

`main` is what we want. Production is what was applied. Nothing goes from one to the other without
two actions of the owner: **merge** a deployment pull request, then **approve** its apply.

## The path of a change

```mermaid
flowchart TB
  pr["Pull request to main"] --> main["main"]
  main --> sign["sign: is every commit signed?"]
  sign -- "no: sign them,<br>move main, start again" --> main
  sign -- "yes" --> ci["ci: the tests of<br>what changed"]
  ci --> release["release: versions, tags,<br>images, charts"]
  release -- "something is<br>not deployed yet" --> plan["plan: what would change<br>in production?"]
  plan -- "nothing" --> stop["no deployment"]
  plan -- "something" --> dpr["issue and<br>deployment pull request"]
  dpr -- "the owner merges" --> wait["the apply waits"]
  wait -- "the owner approves" --> apply["apply"]
  apply --> record["version, changelog,<br>GitHub release"]
```

Everything up to the start of the plans is one run of the workflow **main**, in four steps:

1. **sign** looks at the commits since the last release. When some have no signature, as after a *Rebase
   and merge*, it signs them, moves `main`, and the run ends there, as a success. The push of the signed
   commits starts the run that does the rest.
2. **ci** tests what is not as it last passed on `main`, and what uses it. The job **verified** then records
   what passed, also when something else failed.
3. **release** gives a version, a tag, a changelog and a GitHub release to each component that changed,
   then publishes the images and the charts of `application/`.
   The versions it writes do not make anything be tested again: the job **released** says so in the record.
4. **plans** starts the plan of each deployment that may have something to ship, and no other
   (`scripts/pending-plans.sh`).

Nothing is cancelled when `main` moves on meanwhile: the older run ends without a release, and the newer
one releases for both.

The plans of Ansible and Terragrunt also run every week, to see what changed on the server or at OVHcloud
without a commit. To start one by hand: `gh workflow run ansible-plan`, `terragrunt-plan` or
`kubernetes-plan`.

There are three deployments, one for each layer. Each has its own plan, branch and apply:

| | Terragrunt | Ansible | Kubernetes |
| --- | --- | --- | --- |
| Deploys | `infra/` | the pinned collection, with `inventories/<env>/` | the last release of `kubernetes/` |
| The plan is | `terragrunt plan` | the playbook in check mode | the difference between the objects of two commits |
| It opens a pull request into | `terragrunt/<env>` | `ansible/<env>` | `kubernetes/<env>` |
| Who applies | the pipeline | the pipeline, through SSH | Flux, once the pipeline has moved the branch |
| Version | `terragrunt-<env>` | `ansible-<env>` | `kubernetes-<env>` |
| Changelog | `infra/configs/<env>/` | `inventories/<env>/` | `kubernetes/environments/<env>/` |

The applies run one at a time, in a common queue: each one pushes its record to `main`. An apply that
waits for its approval holds the queue, so **approve it or reject it without delay**.

## Merge and approve

1. Read the pull request: it lists the commits that will be deployed and what would change. The full
   output of Ansible and Terragrunt may hold secrets, so it is in the private bucket. The pull request
   gives the `aws s3 cp` command that reads it, for 7 days.
2. Merge it, with any method. The merge deploys nothing: it only says go.
3. Open the run of the apply, *Review deployments*, and approve it.
4. Wait for the run. It ends with a GitHub release that lists what was shipped, and closes the issue.

To deploy nothing, close the pull request, or leave it open: the next plan updates it.

## What is applied is what you read

**Ansible and Terragrunt** plan again just before they apply, and compare the two plans.

- The same changes: they apply, even if `main` moved on meanwhile.
- Other changes, or a plan that expired: they apply nothing, undo the merge, and a new pull request
  opens.

The comparison uses a digest of each change, `changes.json`, since the plans may hold secrets. For
Ansible it cannot see more than its check mode: a content hidden by `no_log` is compared by its task
only, and a command that the check mode skips is only listed.

**Kubernetes** compares the objects that you merged with the ones of the last release. When another
release changed them meanwhile, it deploys nothing, and a new pull request opens. Otherwise it moves
the branch `kubernetes/<env>` to the signed commit of the release, then waits for Flux, 15 minutes at
most, until every object is ready at exactly this release.

Between the merge and the approval nothing changes in the cluster, although Flux follows the branch:
GitHub made the merge commit, and Flux refuses what the key of the pipelines did not sign.

## Which change triggers what

| Change on `main` | What follows |
| --- | --- |
| a role (`feat`, `fix`, `perf`...) | a release of the collection, whose version is pinned for production, then an Ansible deployment |
| `inventories/production/`, `inventories/signing-key.asc` | an Ansible deployment |
| `kubernetes/` | a release, then a Kubernetes deployment when an object of production changes |
| `infra/configs/production/`, `infra/ovh/`, `infra/modules/` | a Terragrunt deployment |
| `application/` | releases of images and charts. **Nothing is deployed** |
| documentation, tests, ci | nothing |

A commit whose type gives no version (`docs`, `test`, `ci`, `chore`...) makes no release.
[Versions](../reference/versions.md) lists the components, and what multicz decides.

A release of `kubernetes/` that changes nothing for production opens nothing, and goes with the next
one. Development has no pipeline: its Flux applies each signed commit of `main` within a minute or so.

## Deploy a new version of the application

A release of a service publishes its image and its chart. To run it, change `tag` and `digest` together in
`kubernetes/components/vps-<service>/source.yaml`, with a `feat(kubernetes)` or `fix(kubernetes)`
commit. The chart deploys the image of the same release. The digest is the one of the chart in the
registry: a test checks that both name the same thing.

A release of the database (`bdd`) also releases the api and the worker, which embed its models. Name the charts of
`vps-bdd` and of the services that need the new tables in the same commit: the migrations run first, after
[a copy of the database](migrations.md#the-copy-that-comes-first).

When the page itself changed, the chart to deploy is the one of the ssr.

### Check where an image comes from

Each image that the pipelines publish has two signed attestations: the commit and the workflow that built
it, and the list of what it holds (SBOM). Anyone can check them, with
[gh](https://cli.github.com):

```sh
gh attestation verify oci://ghcr.io/goabonga/vps-api:<version> --repo goabonga/vps
gh attestation verify oci://ghcr.io/goabonga/vps-api:<version> --repo goabonga/vps \
  --predicate-type https://cyclonedx.org/bom
```

The first images with attestations are the versions 0.1.1 of the api and of the ssr. The charts have none,
and the cluster does not check them: it trusts the digests that `kubernetes/` names.

## Go back

No pipeline deploys an older version. To go back, undo the change on `main` and let the normal path
bring it: [Go back to an earlier version](../runbooks/go-back.md) has the steps. Give the commit a message such as
`revert(kubernetes): ...`: with the one that Git proposes, nothing is released.

- **Kubernetes.** An upgrade of Cilium, of the api, the page or the worker that fails goes back by
  itself to the previous release, then waits until its files change. The other components stay as they
  are. The branch of the environment is never moved back.
- **Ansible.** A role does not undo what it did when it is turned off. Reverting a value works, since
  the role sets the previous one. To stay on an older collection, remove the mirror of the environment
  in `multicz.toml` and write the wanted tag in `inventories/<env>/requirements.yml`.
- **Terragrunt.** Read the plan twice: some fields of the server, `image_id` above all, reinstall it.

**The tables have a way back of their own**: reverting the release of `vps-bdd` does not undo a migration, see
[The ways back](migrations.md#the-ways-back).

A change of the format of some data, such as a new major version of PostgreSQL, is not undone by a
revert. The way back is a [copy](backup.md) made before the change.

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

## The Kubernetes components

The workflow `kubernetes-updates` runs every Thursday. By hand:

```sh
gh workflow run kubernetes-updates                                    # the versions of 7 days and more
gh workflow run kubernetes-updates -f days=0 -f names="redis grafana" # these ones, now
```

It reads every version that the files of `kubernetes/` pin: charts, files of a project, images, wherever they are
written. A new component is followed without any change. **A version that it cannot read is an error of the run**,
never a silence. Its settings, with their reasons, are in `.github/kubernetes-updates.yaml`: the days to wait, how
many new proposals a run opens, what stays a draft.

- The tag and the digest change together, at every place that has them. A chart takes the images that it was made
  for, and Cilium the Gateway API that it was built with.
- cert-manager and Cilium move one minor version at a time.
- A version that may break, such as a new major one, is a proposal of its own. Its title says it.
- A tag whose digest changed without a new version is told in an issue, and never taken: either the image was built
  again, or someone replaced it.
- The images of the [application](deploy.md) are only listed in the summary: deploying them has its own order.
  An image that the charts of `application/` use too is listed there as well.

The work of `test` is done by two jobs, and `publish` asks the registries again whether each tag has this digest:

| Job | What it says | Runs what was downloaded |
| --- | --- | --- |
| `compare` | the checks of the ci; what changes in the objects, with the rights, the powers of the containers, the definitions and the network rules first; the known vulnerabilities before and after | no |
| `cluster` | starts the version of today in a new cluster, upgrades it with Flux as in production, then runs the tests of the component | yes, on a runner of its own |

Redis, OpenBao, PostgreSQL and Loki get some data before the upgrade, and must still have it after.

**What it does not test**: your data and its size, an upgrade with the load of the server, and going back. The
runner has one node. A component that no test starts is named in the pull request.

An older version of PostgreSQL and OpenBao may refuse the files of a newer one, and their copies are
[off in production](backup.md#turn-it-on). Their pull requests stay drafts, even when the tests pass. Turn the copies on
first, and check the last one with `scripts/backup.py restore production <name> --dry-run`. Then mark them ready.

After the merge, `kubernetes/` is released and the pull request of the deployment [opens](deploy.md).

When nothing is new, a rehearsal goes back to older versions and shows what the pipeline would write, in its run
only:

```sh
gh workflow run kubernetes-updates -f rehearse="redis=8.12.1"
```

To see the versions that it reads, or what Flux deploys, from here:

```sh
uv run scripts/kubernetes_pins.py
uv run scripts/deployed_objects.py production
```

## The images of the application

The workflow `image-updates` runs every day. By hand:

```sh
gh workflow run image-updates                 # what is new
gh workflow run image-updates -f again=true   # test again what is already open
gh workflow run image-updates -f dry_run=true # test, and only show what would be proposed
```

It finds the images in the files of `application/`: the Dockerfiles, the compose files, and the charts. A new
service is followed without any change. An image that is not pinned by a tag and a digest makes the run fail.

| What | When it is proposed |
| --- | --- |
| a newer version, with the same suffix | 7 days after its release. After 2 days, when it corrects a high or critical vulnerability of an image that the cluster runs. An image that only builds or tests also waits until its current version is 30 days old |
| the same tag, made again | at once, when it corrects such a vulnerability. Otherwise when the pin is 30 days old, and only if a known vulnerability or the version of a program inside changes |
| a version that may break | apart, and its title says it. Node.js only once it has a long support |
| another version of Python | an issue without a pull request: the distroless image, the paths of the Dockerfiles and the `pyproject.toml` files change with it |

Debian corrects its packages without a new version of the image, so the same tag, made again, is the usual update. It
does not wait: the ci refuses every change of the application as long as a known vulnerability has a correction. A run
opens 3 pull requests at most, the urgent ones first (`-f limit=5` for more).

- The tests build every image, then run the functional tests, Trivy, the integration tests and OWASP ZAP. For
  the sidecar of the charts, they check the charts and run it in a cluster.
- The issue compares both images: known vulnerabilities, size, user, versions of Python, OpenSSL and the libc.
- The signature is checked for the images whose publisher says how: distroless and uv. When the check fails, the image
  is neither tested nor proposed, and the run fails. The others only have their digest.
- PostgreSQL and Redis follow the version of the cluster: update `kubernetes/` first.

**After the merge**, a new distroless image releases each service, and a new sidecar releases the charts
and the cluster components that use it. An image that only builds or tests releases nothing. The cluster runs a
new release of a service only once its pin changes in `kubernetes/components/vps-*/source.yaml`,
[by hand](deploy.md#deploy-a-new-version-of-the-application).

## The programs of the roles

The workflow `role-updates` runs every Tuesday. By hand:

```sh
gh workflow run role-updates             # the releases of 7 days and more
gh workflow run role-updates -f days=0   # now
```

It follows what the roles download by themselves: today k3s, and Helm, which the
[cilium](../reference/roles/cilium.md) role installs Cilium with. A comment beside the version, in the role,
says where the releases are and how to check them. A role that pins a download without this comment fails the
check `lint`.

- **k3s** follows its [stable channel](https://docs.k3s.io/upgrades/manual#release-channels), and never goes
  past it. A new minor version is a proposal of its own, one minor at a time. It lists the programs of the cluster
  whose support of this Kubernetes must be read by hand.
- **Helm** stays in its major version. A new major version is a proposal of its own.

Each program is downloaded and compared with the SHA-256 of its publisher. Helm also signs it, and the role names
the keys that may: when a new person signs, only an issue is opened, and the key is added by hand once it is known to
be theirs. **k3s signs nothing**: the proof is only as good as its account on GitHub.

The tests run the changed role, and the ones that use it, on real clusters. `tests/k3s/test_upgrade.py` upgrades a
cluster that holds data and a workload, from the release that the role ran before: the node returns, the containers do not
restart, the data remains, and the API still serves what `kubernetes/` uses. The checks of the pull request then run every
component on the new release.

After the merge, the collection is released (`fix`, or `feat` for a new minor), and `ansible-plan` opens the pull request
of the deployment. **Applying a new k3s restarts the API of the only node**: the containers keep running. The tests know neither
the real server nor its load. Kubernetes does not support going back to an earlier minor, and
[nothing has a backup](backup.md).

What it does not follow:

- Cilium, Flux and the Gateway API: the roles take them from `kubernetes/`;
- the packages of Ubuntu that the roles install, such as OpenVPN and nftables: no version is pinned;
- the Python tools of `uv.lock`, the actions of the workflows, and the programs that the ci and the tests download.

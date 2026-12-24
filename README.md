# vps

Ansible automation for OVH infrastructure.

## Prerequisites

### VPS installation

When installing (or reinstalling) the VPS from the OVH control panel,
select the **Ubuntu 26.04** image.

### SSH key for the `ubuntu` user

The image creates a default `ubuntu` user. Ansible connects with it
using an SSH key, which OVH injects at install time.

1. Generate a dedicated key pair on your workstation:

   ```sh
   ssh-keygen -t ed25519 -C "ovh-vps" -f ~/.ssh/ovh_vps
   ```

2. Register the public key (`~/.ssh/ovh_vps.pub`) in the OVH control
   panel, in the SSH keys section of your account.
3. Install or reinstall the VPS with Ubuntu 26.04 and select that key
   in the installation form.
4. Check the connection:

   ```sh
   ssh -i ~/.ssh/ovh_vps ubuntu@<vps-ip>
   ```

If the VPS was installed without a key, either reinstall it with one, or
copy the key using the password OVH sent by email:

```sh
ssh-copy-id -i ~/.ssh/ovh_vps.pub ubuntu@<vps-ip>
```

## Roles

The `goabonga.vps` collection ships the roles, which the `goabonga.vps.site`
playbook applies to every host.

| Role | Description | Variables |
| --- | --- | --- |
| `version` | echoes the version being deployed on the host | `deployment_version`, set by the environment or passed with `-e` |
| `sysctl` | manages kernel parameters: validates them, writes them to a file of `/etc/sysctl.d`, applies and verifies them at runtime, with the `security`, `network`, `memory` and `filesystem` profiles; it does nothing until parameters or profiles are given | `sysctl_enabled`, `sysctl_parameters`, `sysctl_profiles`, `sysctl_persistent`, `sysctl_apply`, `sysctl_verify`, `sysctl_strict`, `sysctl_config_file`, described by `ansible-doc -t role goabonga.vps.sysctl` |
| `ssh` | manages the settings of the SSH server in one file that sshd reads first; after a change a new connection must succeed, otherwise the host puts the previous settings back by itself; it does nothing until settings are given | `ssh_settings`, `ssh_rollback_delay`, described by `ansible-doc -t role goabonga.vps.ssh` |
| `firewall` | closes every port of the host but the given ones, over IPv4 and IPv6, in an nftables table of its own; after a change a new connection must succeed, otherwise the host puts the previous rules back by itself; it does nothing until `firewall_enabled` is true | `firewall_enabled`, `firewall_tcp_ports`, `firewall_udp_ports`, `firewall_trusted_interfaces`, `firewall_rollback_delay`, described by `ansible-doc -t role goabonga.vps.firewall` |
| `openvpn` | runs an OpenVPN server that gives access to the host, whose devices are managed over SSH from a small menu; it does nothing until `openvpn_host` is given | `openvpn_host`, `openvpn_port`, `openvpn_network`, `openvpn_admin_keys`, described by `ansible-doc -t role goabonga.vps.openvpn` |
| `k3s` | runs a k3s cluster of one node, at a release checked with its SHA-256, without the parts that give it a network and entrances (flannel, kube-proxy, network policies, ServiceLB, Traefik, Gateway API): the node is not ready until another program provides them; k3s only uses IPv4 with the Internet, to fetch the images too; it does nothing until `k3s_enabled` is true | `k3s_enabled`, `k3s_version`, `k3s_checksum`, `k3s_api_names`, described by `ansible-doc -t role goabonga.vps.k3s` |
| `cilium` | installs Cilium and the definitions of the Gateway API in the cluster of the `k3s` role, for its network, its network policies, its load balancers and its entrances; they are installed once, then the role never changes them; it does nothing until `cilium_enabled` is true | `cilium_enabled`, `cilium_url`, `cilium_digest`, `cilium_values`, `cilium_gateway_api_url`, `cilium_gateway_api_commit`, described by `ansible-doc -t role goabonga.vps.cilium` |
| `flux` | installs Flux in the cluster of the `k3s` role, once, and again when `flux_repair` is true; given a public Git repository, Flux applies one of its directories, from a branch or a tag, and refuses a commit that no given PGP key signed; it needs no credentials; it does nothing until `flux_enabled` is true | `flux_enabled`, `flux_url`, `flux_digest`, `flux_patches`, `flux_repair`, `flux_repository`, `flux_path`, `flux_branch`, `flux_tag`, `flux_public_keys`, described by `ansible-doc -t role goabonga.vps.flux` |

### Devices of the VPN

The devices are not in the inventory: they are managed on the host, with the SSH keys
of `openvpn_admin_keys` (by default, the ones of the account Ansible connects with).
`ssh vpn@<host>` opens a menu, and each command also works alone:

```sh
ssh vpn@<host> add phone
ssh vpn@<host> show phone > phone.ovpn   # to import in the OpenVPN application
ssh vpn@<host> list
ssh vpn@<host> renew phone               # a new key, the previous one is refused
ssh vpn@<host> remove phone              # cut at once
```

A profile holds the key of the device: delete the file once it is imported. The other
devices stay connected whatever the command. The `vpn` account opens nothing but this
menu: no shell, no copy of files, no tunnel.

The VPN gives access to the host, at the first address of `openvpn_network`. The
traffic of the devices to the Internet does not go through it. The keys and the devices
are in `/etc/openvpn/goabonga-vps` only: without a copy of it, a lost host means
creating the devices again.

## Cluster

What runs in the k3s cluster is described in `kubernetes/`, with its own version. The
roles install its network and Flux in a new cluster, then Flux applies the directory. See
[kubernetes/README.md](kubernetes/README.md).

## Infrastructure

The OVHcloud resources (the VPS and the storage of the Terraform state) are
managed with Terragrunt and OpenTofu in `infra/`, with their own plan, pull
request and apply pipelines (`terragrunt-plan` and `terragrunt-apply`, on the
`terragrunt/<env>` branches). See [infra/README.md](infra/README.md).

The application for the cluster is in `application/`, with its own tools. See
[application/README.md](application/README.md).

## Usage

The repository follows the standard Ansible layout:

```
ansible.cfg
inventories/<env>/hosts.yml           # hosts of the environment
inventories/<env>/group_vars/all/     # variables (main.yml, ansible.yml)
inventories/signing-key.asc           # public key of the pipelines, that Flux trusts
inventories/<env>/requirements.yml    # collection release pinned for the environment
inventories/<env>/CHANGELOG.md        # what each deployment shipped
playbooks/site.yml                    # entry point
roles/                                # reusable roles
```

The `production` inventory targets the VPS as the `ubuntu` user and reads
its connection settings from environment variables:

| Variable | Description | Default |
| --- | --- | --- |
| `VPS_HOST` | IP address or hostname of the VPS | required |
| `VPS_SSH_KEY` | path to the SSH private key | `~/.ssh/ovh_vps` |

Roles are used through the collection (`goabonga.vps.version`). Install the
one of the working tree in `./collections`, then check that the VPS is
reachable (the `version` role echoes the version being deployed on the host):

```sh
scripts/install-collection.sh local
export VPS_HOST=<vps-ip>
uv run ansible-playbook -i inventories/production goabonga.vps.site
```

## Development environment

`inventories/development` targets a VM on local KVM, created from the same
Ubuntu 26.04 cloud image as the VPS, with the same `ubuntu` user. It needs
libvirt (system connection, your user in the `libvirt` group), a `default`
network, a storage pool named `images`, `qemu-img` and `xorriso`.

```sh
scripts/dev-vm.sh up        # create (first time), start, wait for SSH
scripts/install-collection.sh local
uv run ansible-playbook -i inventories/development goabonga.vps.site
scripts/dev-vm.sh ssh       # shell on the VM
scripts/dev-vm.sh down      # shut it down (destroy deletes it)
```

The VM always answers at `192.168.122.61` (a DHCP reservation on the
`default` network), so no variable is needed. The SSH key pair and the
downloaded image are generated once in `.dev/` (not committed) and reused
when the VM is recreated. This environment uses the collection of the working
tree, not a pinned release, to try roles before they are released, so it has
no `requirements.yml`. The collection installed in `./collections` is shared
with the pinned installs (`scripts/install-collection.sh <env>`): the last one
installed wins.

## Releases and deployment

Components are versioned by [multicz](https://goabonga.github.io/multicz/)
from Conventional Commits. `multicz.toml` holds the rules and the collection; every other
component is described next to its files, in a `multicz.component.toml`:

- `collection` (roles, playbooks, plugins, `galaxy.yml`) is released on
  every push to `main`, tagged `collection-v<version>`;
- `kubernetes` (what Flux applies in the clusters, `kubernetes/`) is released the same
  way, tagged `kubernetes-v<version>`;
- `kubernetes-<env>` tracks the release of `kubernetes/` that runs in the cluster of an
  environment, and is bumped only once Flux applied it, with the changelog of what was
  deployed in `kubernetes/environments/<env>/CHANGELOG.md`;
- `ansible-<env>` tracks what is applied on an environment
  (`inventories/<env>/`) and is bumped only after a successful apply. Its
  version is the `deployment_version` variable of
  `inventories/<env>/group_vars/all/ansible.yml`: the pipelines compute the
  next one (`scripts/next-ansible-version.sh`) and pass it to the playbooks
  with `-e deployment_version=...`, so roles and templates can use it while
  deploying; multicz records the same value after a successful apply, with
  the changelog of what was shipped in `inventories/<env>/CHANGELOG.md`
  (cleaned by `scripts/format-changelog.sh`, a multicz `post_bump` hook).

A deployment never runs the working tree. Each environment pins a release of
the collection in `inventories/<env>/requirements.yml` (a git tag such as
`collection-v0.2.0`), and the plan and the apply install it
(`scripts/install-collection.sh <env>`) and run its playbook
`goabonga.vps.site`. Each release of the collection rewrites the pinned tag
(a multicz mirror), so the next plan sees a pending deployment; remove the
mirror of an environment to pin it by hand, for instance to let staging
follow the releases while production waits. Only one version of the
collection can be used in a run.

Everything that a push to `main` starts is in one run of the **main** workflow:

1. **sign**: when the push holds commits without a signature, it signs them, moves `main`, and
   stops there. That push starts the run that does the rest;
2. **ci**: every test;
3. **release**: one version, tag, changelog and GitHub release for each component that
   changed. The images and the charts of `application/` are published on `ghcr.io`;
4. **plans**: starts the plan workflow of each deployment that has something to ship, as
   `multicz changed` says (`scripts/pending-plans.sh`).

Nothing is cancelled when `main` moves on meanwhile: the older run ends without a release, and
the newer one releases for both.

Each published image comes with two signed attestations: the commit and the workflow that built
it, and the list of what it holds (SBOM). To check them:

```sh
gh attestation verify oci://ghcr.io/goabonga/vps-api:<version> --repo goabonga/vps
gh attestation verify oci://ghcr.io/goabonga/vps-api:<version> --repo goabonga/vps \
  --predicate-type https://cyclonedx.org/bom
```

Deployment follows a plan, pull request, apply flow:

1. once `main` was tested and released, and holds something that an environment does not
   have, `goabonga.vps.site` is run in check mode (**ansible-plan** workflow,
   `ansible-<env>-plan` GitHub environment). It also runs every week, to see what changed on
   the host without a commit, and by hand: `gh workflow run ansible-plan`;
2. if the dry run reports changes, or if `main` differs from
   `ansible/<env>` on the deployed paths, a tracking issue and a pull
   request from `plan/ansible-<env>` (one commit, with the files of `main`) into
   `ansible/<env>` are opened (both assigned to
   the `DEPLOY_ASSIGNEE` user). The issue only lists what is pending (check
   mode and commits not deployed yet); the pull request starts with a
   reference to the issue, repeats it, adds the version to deploy and lists the
   changed files. The diff and the full check output are not posted, since the
   repository is public: the output is stored in the private state bucket, and
   the pull request gives the `aws s3 cp` command to read it;
3. merging that pull request is the go signal: the **ansible-apply**
   workflow (`ansible-<env>-apply` GitHub environment), once approved, realigns `ansible/<env>` on `main`,
   computes the version, runs the playbook for real, bumps `ansible-<env>`
   with a signed release commit, fast-forwards `main` onto it (so the
   release commit and tag come back onto `main`), moves `ansible/<env>` to
   the same commit, publishes the GitHub release `ansible-<env>-v<version>`
   (its notes list what the deployment shipped) and closes the issue.

Before it applies, **ansible-apply** makes its own check and compares it with the
one shown by the merged pull request:

- same changes: it applies, even if `main` moved on meanwhile;
- other changes (the host or `main` changed), or a stored check that expired: it
  applies nothing, undoes the merge (`ansible/<env>` goes back to where it was)
  and starts **ansible-plan** again, which opens a new pull request.

When the stored check cannot be read for another reason (access refused, storage
unavailable), it tries again for a minute, then fails with the error code and
keeps the merge: run the failed job again.

The comparison uses `changes.json`, stored next to `plan.txt`: the tasks and the
items that would change, and a hash of their diffs and arguments. It also lists
the tasks that the check mode has to skip, such as a command without
`changed_when: false`. It cannot see more than the check: a content hidden by
`no_log` is compared by its task only, and what changes on the host between the
second check and the apply, made one after the other, is not noticed.

To see it on the development VM, once the collection is installed:

```sh
scripts/ansible-check.sh development test /tmp/changes.json
```

The Ansible, Terragrunt and Kubernetes applies run one at a time, in a common queue: each
pushes its release commit to `main`, which rejects the second of two at once.

Use any merge method for the deploy pull request. GitHub recreates the
commits of a *rebase and merge* (unsigned, with new hashes), but the apply
throws them away: `ansible/<env>` is always rebuilt from `main`, so both
branches only hold the original signed commits, no duplicate, plus one
signed release commit per deployment. Nothing needs re-signing.

### What runs in the clusters

Flux deploys `kubernetes/`, Ansible does not. The cluster of the VPS follows the branch
`kubernetes/production`, which only holds deployed releases (the development VM follows
`main`):

1. once **release** succeeded on `main`, the **kubernetes-plan** workflow compares the last
   `kubernetes-v*` tag with `kubernetes/<env>`: the objects that Flux applies in this
   environment (`scripts/kubernetes-render.py`), not the files. When they differ, it opens
   a tracking issue and a pull request into `kubernetes/<env>`, with the diff. A release
   that changes nothing for the environment opens nothing, and goes with the next one;
2. merging that pull request is the go signal: the **kubernetes-apply** workflow
   (`kubernetes-<env>-apply` GitHub environment), once approved, moves `kubernetes/<env>`
   to the signed commit of the release;
3. it waits, for 15 minutes at most, until Flux runs exactly this release
   (`scripts/kubernetes-wait.py`). The API of the cluster is not open to the Internet: it
   reads it through ssh, on the host;
4. it bumps `kubernetes-<env>` with a signed release commit on `main`, publishes the GitHub
   release `kubernetes-<env>-v<version>` and closes the issue. `kubernetes/<env>` stays on
   the deployed release.

Between the merge and the approval nothing changes in the cluster: Flux refuses the commits
that GitHub creates, which the key of the pipelines did not sign.

When another release, with other objects, came before the approval, nothing is deployed: the
merge is undone and a new pull request opens. When Flux fails, nothing is recorded:

- after a passing problem, run the failed job again;
- otherwise fix `kubernetes/` on `main`: the next release opens its own pull request.

The branch is not moved back. A failed upgrade of Cilium goes back to the previous release
by itself.

### One-time setup

- Secret `GH_PAT` (repository): a personal access token with write access
  to contents, pull requests, issues and workflows. The **token** workflow
  checks it every day and opens an issue when it is missing, refused, or
  expires within 14 days; it closes the issue once the token is renewed
  (`gh workflow run token` checks it at once).
- Optional variable `ALERT_APP_CLIENT_ID` and secret `ALERT_APP_PRIVATE_KEY`
  (repository): the client id and a private key of a GitHub App installed on
  this repository only, with the *Issues: read and write* permission and no
  webhook. The **token** workflow opens its issue as this App, or as
  `github-actions[bot]` without it.
- Variable `DEPLOY_ASSIGNEE` (repository): the GitHub user the deploy pull
  requests and issues are assigned to (defaults to the owner of `GH_PAT`):
  `gh variable set DEPLOY_ASSIGNEE --body goabonga`.
- Variable `DEPLOY_REVIEWER` (repository): the GitHub user asked to review
  the deploy pull requests (defaults to the assignee). GitHub refuses a
  review request addressed to the pull request's author, so this only works
  when the pull requests are not opened by that same user.
- Secrets `VPS_HOST`, `VPS_SSH_KEY` and `VPS_KNOWN_HOSTS` in both the
  `ansible-production-apply` and `ansible-production-plan` environments. `VPS_KNOWN_HOSTS` is the
  `known_hosts` line of the VPS (`ssh-keyscan -t ed25519 <vps-ip>`), whose
  fingerprint must be checked against the one shown on the VPS
  (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). The pipelines refuse
  any other host key, so update it after reinstalling the VPS.
- Secrets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in both the
  `ansible-production-plan` environment, to store the check in the state bucket,
  and the `ansible-production-apply` one, to read it back. They are created by the bootstrap and written by
  `infra/scripts/push-secrets.sh` (see
  [infra/README.md](infra/README.md#credentials-of-the-pipelines)). Without them
  the plan still runs, but its output is not stored and nothing can be applied.
- Optional secrets `GPG_PRIVATE_KEY` and `GPG_PASSPHRASE` to sign release
  commits and tags. The committer then takes the identity of the key (its
  e-mail must be one of its uids and the public key added to your GitHub
  account for the commits to show as verified).
- Create the deployment branch once at the root commit, so the first
  deployment shows up as a pending pull request:
  `git push origin "$(git rev-list --max-parents=0 main)":refs/heads/ansible/production`,
  and protect it so only the owner can trigger an apply.
- Secrets `VPS_HOST`, `VPS_SSH_KEY` and `VPS_KNOWN_HOSTS`, with the same values, in the
  `kubernetes-production-apply` environment.
- Create the branch that Flux follows once, at a release:
  `git push origin 'kubernetes-v0.1.0^{commit}:refs/heads/kubernetes/production'`. The
  `production` inventory reads the versions of Cilium and Flux there, for a new cluster.
- GitHub environments: `.github/environments/` holds one file per environment,
  with the branches allowed to use it (`ansible/*` for
  `ansible-production-apply`, `kubernetes/*` for `kubernetes-production-apply`, `main` for
  `ansible-production-plan`) and the users
  who must approve its jobs (the owner, for the applies). Create or update them
  (idempotent) with `gh`, before adding their secrets, which stay manual:

  ```sh
  scripts/apply-environments.sh --check   # only show the differences
  scripts/apply-environments.sh
  ```

An apply waits for its approval (*Review deployments* on the run), and holds the
queue of the applies meanwhile: approve or reject it without delay.

To add an environment:

1. create `inventories/<env>/` with a `requirements.yml` pinning the collection:
   the pipelines only deploy the inventories that have this file;
2. add its `ansible-<env>` component to `inventories/multicz.component.toml`, and its mirror
   to the `collection` component of `multicz.toml`;
3. add `ansible-<env>-plan.json` and `ansible-<env>-apply.json` to
   `.github/environments/`, run `scripts/apply-environments.sh`, then add the
   secrets of both environments;
4. create the `ansible/<env>` branch at the root commit, as above.

## Branch protection and signed commits

Only signed commits should reach `main`. The rulesets in
`.github/rulesets/` protect `main` (pull request, the `lint`, `syntax`, `collection`, `roles`,
`kubernetes`, `application`, `workflows`, `audit`, `infra-fmt`, `infra-test`, `infra-docs`, `multicz` and `signatures` checks, signed commits, no
force push or deletion) and the
`ansible/*`, `terragrunt/*` and `kubernetes/*` branches (pull request, signed commits, no force
push or deletion). Repository admins bypass them, so the pipelines can push
releases with the personal access token.

Apply them (idempotent) with `gh`; this needs a plan that supports rulesets
on private repositories, or a public repository:

```sh
scripts/apply-rulesets.sh
```

The `signatures` check fails on a pull request containing a commit that
GitHub does not show as verified. Add the `resign` label to the pull
request (owner only) to run the **resign** workflow: it rebases the branch
on `main`, re-signs every commit with the GPG key and pushes the result
back, so the commits that get merged are signed. It needs the `GH_PAT`,
`GPG_PRIVATE_KEY` and `GPG_PASSPHRASE` secrets.

GitHub's *Rebase and merge* recreates the commits of a pull request and does
not sign them. When commits without any signature land on `main`, the
**resign-main** workflow replays them on the previous head, re-signs them
with the GPG key and moves `main` with an explicit lease (the hashes change,
so pull again). The rewritten head starts a new ci, release and plan chain,
and the release workflow waits for it: its gate refuses unsigned commits.
The chain of the replaced head stops early: its ci run is cancelled, or, when
ci was faster, nothing is released and the plan workflows do not plan.
Only commits with no signature at all are rewritten, so the rewrite does
not loop.

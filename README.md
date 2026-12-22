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
| `netns` | manages Linux network namespaces declaratively: one veth pair per interface in a star around the host, IPv4 and IPv6 addresses, routes, MTU, a `resolv.conf` and kernel parameters per namespace, and a systemd unit rebuilding each at boot; it adds no NAT, no filtering and no forwarding unless asked, and never touches an interface or a namespace it did not create; it installs nothing until a namespace is declared | `netns_enabled`, `netns_namespaces`, `netns_ip_forward`, `netns_ipv6_forward`, `netns_prune`, `netns_force_remove`, `netns_verify`, `netns_config_dir`, `netns_dns_dir`, `netns_helper`, `netns_unit`, `netns_sysctl_file`, described by `ansible-doc -t role goabonga.vps.netns` |

### Network namespaces

The `netns` role gives a service a network of its own. It handles the network
resources only: the packages and the configuration of the service stay in the
role of the service.

```
                       HOST
                         |
              routing table of the host
                         |
           +-------------+-------------+
           |             |             |
      veth-squid     veth-oidc     veth-stepca
           |             |             |
         squid          oidc         stepca
```

Each namespace has its own veth pair, and there is no bridge: the namespaces
reach each other through the routing of the host, which is where they can be
filtered. A namespace is declared in the inventory:

```yaml
netns_namespaces:
  - name: squid
    interfaces:
      - name: eth0                  # the end inside the namespace
        host_name: veth-squid       # the end on the host, 15 characters at most
        ipv4:
          address: 10.200.3.2/30
          gateway: 10.200.3.1
        host_ipv4:
          address: 10.200.3.1/30
        # also: ipv6, host_ipv6, mtu, default_route, routes
    dns:
      nameservers: [10.200.2.2]
      search: [int.example.com]
    sysctl:
      net.ipv4.conf.all.arp_ignore: 1
  - name: oidc
    state: absent                   # deletes it, refused while it is in use
```

Everything is checked before the host is touched: the syntax of the addresses,
the gateways, the networks that overlap between namespaces or with a network the
host already uses, the names declared twice and the names over 15 characters.
A second run changes nothing, `--check` and `--diff` work, and the role never
changes an interface or a namespace it did not create (they carry a mark that
the role puts on its own).

#### Running a service in its namespace

The packages and the configuration are installed on the host as usual: a
namespace holds processes, not files. Only the way the process starts changes,
and the role of the service asks for it with the `attach` entry point of this
role, for example in a `squid` role:

```yaml
- name: Run squid in its namespace
  ansible.builtin.include_role:
    name: goabonga.vps.netns
    tasks_from: attach
  vars:
    netns_attach_unit: squid.service
    netns_attach_namespace: squid
```

It writes a drop-in for the unit with `NetworkNamespacePath=/run/netns/squid`,
`Requires=` and `After=` on the unit that builds the namespace, so that the
service starts only once the namespace exists and is configured, and restarts
the service if it was running. The service must listen on the address of the
namespace, here `10.200.3.2`, not on the one of the host.

The namespaces are in `/run/netns`, which does not survive a reboot: the unit
`goabonga-netns@<name>.service` rebuilds each of them at boot with the same
program Ansible uses, and is active only when the interfaces and the routes it
finds match the description.

#### DNS

`ip netns exec <name> …` reads `/etc/netns/<name>/resolv.conf`. A service
started by systemd with `NetworkNamespacePath=` does not: the `attach` entry
point binds that file onto the `/etc/resolv.conf` of the unit, in its own mount
namespace, whatever manages the one of the host (`systemd-resolved` included).
The role runs no DNS server, and never changes the `/etc/resolv.conf` of the host.

#### Filtering, forwarding and Kubernetes

The role opens no port, adds no NAT and changes no rule of the firewall. The
traffic between namespaces and the host is yours to allow, in nftables, on the
`veth-*` interfaces of the host. Packets pass from one namespace to another
only when the host routes them: set `netns_ip_forward` (and `netns_ipv6_forward`)
to turn it on, which the role never turns off, as something else may need it.
Without NAT a namespace has no access to the outside: a service that needs it
goes through a proxy or through a rule of yours.

k3s, containerd and the network plugin of the cluster stay in the network
namespace of the host, and nothing in the role touches them. Use addresses that
do not overlap their networks (`10.42.0.0/16` and `10.43.0.0/16` for k3s).

#### Removal and limits

`state: absent` deletes the interfaces and the namespace the role created, its
description and its DNS file, and refuses while a process or a unit uses the
namespace (`netns_force_remove` allows it). A namespace that is merely no longer
declared is left alone, unless `netns_prune` is set, and one the role did not
create is never deleted. A namespace does not isolate the processes or their
privileges: it separates their network only.

Changing the interfaces of a namespace does not touch the network interface of
the host that SSH uses, so it does not cut the connection, but a gateway or a
route that overlaps a network you reach the host through would: the role refuses
an address that overlaps a network the host already uses.

To investigate, `ip netns list`, `ip -n <name> addr`, `ip -n <name> route`,
`systemctl status goabonga-netns@<name>`, and `goabonga-netns check -` with the
description of the namespace (`/etc/goabonga-netns/<name>.json`) on its standard
input, which lists what differs. The program is tested in namespaces of its own
(`uv run pytest tests/netns/test_goabonga_netns.py`).

## Infrastructure

The OVHcloud resources (the VPS and the storage of the Terraform state) are
managed with Terragrunt and OpenTofu in `infra/`, with their own plan, pull
request and apply pipelines (`terragrunt-plan` and `terragrunt-apply`, on the
`terragrunt/<env>` branches). See [infra/README.md](infra/README.md).

## Usage

The repository follows the standard Ansible layout:

```
ansible.cfg
inventories/<env>/hosts.yml           # hosts of the environment
inventories/<env>/group_vars/all/     # variables (main.yml, ansible.yml)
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
from Conventional Commits (see `multicz.toml`):

- `collection` (roles, playbooks, plugins, `galaxy.yml`) is released on
  every push to `main`, tagged `collection-v<version>`;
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

Deployment follows a plan, pull request, apply flow:

1. once **ci** and **release** succeeded on `main`, `goabonga.vps.site` is
   run in check mode (**ansible-plan** workflow, `ansible-<env>-plan` GitHub
   environment), so the dry run never runs alongside ci and always sees
   the released `main`;
2. if the dry run reports changes, or if `main` differs from
   `ansible/<env>` on the deployed paths, a tracking issue and a pull
   request from `plan/ansible-<env>` (the last non-release commit of `main`) into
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

The Ansible and Terragrunt applies run one at a time, in a common queue: each
pushes its release commit to `main`, which rejects the second of two at once.

Use any merge method for the deploy pull request. GitHub recreates the
commits of a *rebase and merge* (unsigned, with new hashes), but the apply
throws them away: `ansible/<env>` is always rebuilt from `main`, so both
branches only hold the original signed commits, no duplicate, plus one
signed release commit per deployment. Nothing needs re-signing.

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
- GitHub environments: `.github/environments/` holds one file per environment,
  with the branches allowed to use it (`ansible/*` for
  `ansible-production-apply`, `main` for `ansible-production-plan`) and the users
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
2. add its `ansible-<env>` component to `multicz.toml`, and its mirror to the
   `collection` component;
3. add `ansible-<env>-plan.json` and `ansible-<env>-apply.json` to
   `.github/environments/`, run `scripts/apply-environments.sh`, then add the
   secrets of both environments;
4. create the `ansible/<env>` branch at the root commit, as above.

## Branch protection and signed commits

Only signed commits should reach `main`. The rulesets in
`.github/rulesets/` protect `main` (pull request, the `lint`, `syntax`, `collection`, `roles`,
`workflows`, `audit`, `infra-fmt`, `infra-test`, `infra-docs`, `multicz` and `signatures` checks, signed commits, no
force push or deletion) and the
`ansible/*` and `terragrunt/*` branches (pull request, signed commits, no force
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

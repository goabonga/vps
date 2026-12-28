# Development

The development environment is a virtual machine on your computer, made from the same Ubuntu 26.04 image
as the server, with the same user `ubuntu`.

## The virtual machine

It needs libvirt with its system connection, your user in the group `libvirt`, and a storage pool named
`images`. The VM has 8 GB of memory, as the server, and 2 processors.

```sh
scripts/dev-vm.sh up        # create it the first time, start it, wait for SSH
scripts/dev-vm.sh ssh       # a shell on it
scripts/dev-vm.sh down      # shut it down ("destroy" deletes it)
```

A VM made before with less memory gets the 8 GB when it starts again: `down`, then `up` once it is off. A VM
made before it had this network must be made again: `destroy`, then `up`.

It always answers at `10.34.61.10`, alone on a network of libvirt that `up` makes, `vps-dev`. If this
computer already uses `10.34.61.0/24`, `up` says it: change the address in `inventories/development/hosts.yml`,
and the network is the `/24` around it. Its SSH key and the image it comes from are made once in `.dev/`,
which Git ignores.

## Run the stack from your code

One command does it all: the VM, the playbook, the keys, the images of `application/`, and Flux.

```sh
scripts/dev-vm.sh deploy                      # the working tree, with what is not committed
scripts/dev-vm.sh deploy --branch <name>      # a branch, a tag or a commit, without a checkout
scripts/dev-vm.sh deploy --build api,ssr      # build these services only, or "all"
scripts/dev-vm.sh reset                       # go back to main on GitHub and the released images
```

It needs `uv sync` first, and the `step` command of Smallstep. The first time, it asks for the password of the
root key of the environment, in the middle: stay near. At the end, it says what runs, the addresses to open, the
line to add in `/etc/hosts`, and how long each step took: about ten minutes for a new VM, one or two after a change
of a service, some seconds when nothing changed. When something fails, correct it and run the same command again:
what is done is not done again.

- **Flux follows a repository inside of the VM.** The files are committed there, signed by a key that is made in
  the VM and that only the VM trusts. Nothing is pushed.
- **Only what changed since `origin/main` is built**: a service, its chart, or what it embeds, such as the `bdd`
  in the `api`. The others run the released images that `kubernetes/` names, so `main` runs only these. With
  `--build`, a service that changed and is left out is named in a warning.
- **The images are built in the VM** by BuildKit, as in the ci, and given to k3s. They are named
  `localhost/vps-<service>:<version>-local-<content>`, and Kubernetes never looks for them in a registry. The
  digest of what runs is compared with what was built, and the commit is in the label
  `org.opencontainers.image.revision`, with `-dirty` for changes that are not committed. BuildKit only runs during
  a build, with 2 GB of memory at most. What it keeps takes about 2 GB of the disk, until `reset`.
- **The playbook only runs again when something that it reads changed.**
- **Files that Git ignores are never sent**, nor new ones that are named as a secret, such as `.env` or `*.key`.

> **The playbook of a branch runs on your computer, with your rights**, as every playbook. Read the code of somebody
> else, or of a fork, before you give it to `--branch`.

A branch may leave data that `main` does not know, such as a migration of the database: `reset` keeps the data.
For a clean start, make a new VM: `scripts/dev-vm.sh destroy`, then `deploy`. The keys of the previous VM stay in
`~/.local/share/goabonga-vps/`. The authority is used again. OpenBao makes a new recovery key, and the old one
gets the date in its name.

## Open the pages of the VPN

Grafana and the console of the accounts only answer to the devices of the VPN, in the VM as in production. To open them from this
computer, without a device:

```sh
scripts/dev-vm.sh pages                # until Ctrl+C
scripts/dev-vm.sh pages --password     # says the password of the user admin of Grafana too
```

It prints the line that `/etc/hosts` needs. The pages then open at their real names, which is what their certificates and
their sign-in expect. The network of the VPN does not change: a tunnel of SSH goes from `127.0.0.2` on this computer to the
VM, which calls the gateway itself. `sudo` is only for the port 443, and nothing stays once it stops.

To try what a device does, [add one](../operations/vpn.md#give-access-to-someone) to the VPN of the VM instead.

## Step by step

This is what `deploy` runs, but with Flux on `main`:

```sh
scripts/dev-vm.sh up
scripts/install-collection.sh local
uv run ansible-playbook -i inventories/development goabonga.vps.site
```

The roles come from the working tree, not from a release: this is where a change is tried first.
`scripts/install-collection.sh` puts the collection in `./collections`, so run it again after each change
of a role.

> The pinned release of an environment goes into the same directory. The last one installed wins.

## The cluster of the VM

The playbook also installs k3s, Cilium and Flux. **Without `deploy`, Flux follows the branch `main` on GitHub**, not
your files.

The network, cert-manager and the public gateway work at once. Redis, PostgreSQL, OpenBao, the monitoring and
the application wait for step-ca, whose keys are not in Git. `deploy` makes them. To do it yourself, once for each VM:

```sh
export KUBECTL="ssh -i .dev/ssh/id_ed25519 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  ubuntu@10.34.61.10 sudo k3s kubectl"
scripts/step-ca.py init development
unset KUBECTL
```

Flux then goes on by itself, with nothing to commit. OpenBao also needs [its own
keys](../operations/certificates.md#the-keys-of-openbao). With the same
`KUBECTL`, the accounts need theirs, once OpenBao runs: `scripts/openbao.py make auth/auth encryption-keys`, then the
secret of Grafana: `scripts/openbao.py share auth/auth monitoring/grafana grafana-client`, and
[the three of the sign-in of the page](../operations/accounts.md#turn-the-sign-in-of-the-page-on).
[Their first administrator](../operations/accounts.md#start-them-the-first-time) comes by a command.

**To check a change of `kubernetes/`, run the tests of its component.** They serve your files to Flux in the
VM, and make an authority for the time of the test.

## Tests

```sh
uv run ansible-lint
uv run --only-group ci ruff check .
uv run --group release pytest tests/ci                   # the scripts of the pipelines
uv run --only-group release multicz validate --strict
uv run pytest tests/environments                         # the values of each environment
uv run pytest --target development                       # everything, in the VM: long
uv run pytest --target development tests/ssh             # one role
uv run pytest --target development tests/redis           # one component, and what it waits for
```

The tests change the VM for real: they run a role or apply a component, look at the result, and put back
what they changed. `--target runner` is refused outside of GitHub Actions, since it would change your
computer.

To see what the roles would change in the VM, as the plan of a deployment does:

```sh
scripts/ansible-check.sh development test /tmp/changes.json
```

A pull request only runs the tests that its commits need. To know which ones:

```sh
git fetch origin '+refs/multicz/verified:refs/multicz/verified'
uv run --only-group release scripts/changed-tests.py
```

The services of the application are also tested together, in a real browser, then attacked by OWASP ZAP:
[application/README.md](https://github.com/goabonga/vps/blob/main/application/README.md#testing-the-services-together)
tells how to run this on your computer. The ci also looks for secrets, known vulnerabilities and unsafe
settings: see
[Security checks](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md#security-checks).

[CONTRIBUTING.md](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md) has the rules of the commits, and
the other checks.

# Development

The development environment is a virtual machine on your computer, made from the same Ubuntu 26.04 image
as the server, with the same user `ubuntu`.

## The virtual machine

It needs libvirt with its system connection, your user in the group `libvirt`, and a storage pool named
`images`. The VM has 8 GB of memory, as the server, and 2 processors.

```sh
scripts/dev-vm.sh up        # create it the first time, start it, wait for SSH
scripts/install-collection.sh local
uv run ansible-playbook -i inventories/development goabonga.vps.site
scripts/dev-vm.sh ssh       # a shell on it
scripts/dev-vm.sh down      # shut it down ("destroy" deletes it)
```

A VM made before with less memory gets the 8 GB when it starts again: `down`, then `up` once it is off. A VM
made before it had this network must be made again: `destroy`, then `up`.

It always answers at `10.34.61.10`, alone on a network of libvirt that `up` makes, `vps-dev`. If this
computer already uses `10.34.61.0/24`, `up` says it: change the address in `inventories/development/hosts.yml`,
and the network is the `/24` around it. Its SSH key and the image it comes from are made once in `.dev/`,
which Git ignores.

The roles come from the working tree, not from a release: this is where a change is tried first.
`scripts/install-collection.sh` puts the collection in `./collections`, so run it again after each change
of a role.

> The pinned release of an environment goes into the same directory. The last one installed wins.

## The cluster of the VM

The playbook also installs k3s, Cilium and Flux. **Flux then follows the branch `main` on GitHub**, not your
files: it is a way to see what is merged, not to try a change of `kubernetes/`.

The network, cert-manager and the public gateway work at once. Redis, PostgreSQL, OpenBao, the monitoring and
the application wait for step-ca, whose keys are not in Git. Make them once for each VM:

```sh
export KUBECTL="ssh -i .dev/ssh/id_ed25519 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  ubuntu@10.34.61.10 sudo k3s kubectl"
scripts/step-ca.py init development
unset KUBECTL
```

Flux then goes on by itself, with nothing to commit. OpenBao also needs [its own
keys](../operations/certificates.md#the-keys-of-openbao).

**To try a change of `kubernetes/`, run the tests of its component.** They serve your files to Flux in the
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
uv run --only-group release scripts/changed-tests.py origin/main
```

The services of the application are also tested together, in a real browser, then attacked by OWASP ZAP:
[application/README.md](https://github.com/goabonga/vps/blob/main/application/README.md#testing-the-services-together)
tells how to run this on your computer. The ci also looks for secrets, known vulnerabilities and unsafe
settings: see
[Security checks](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md#security-checks).

[CONTRIBUTING.md](https://github.com/goabonga/vps/blob/main/CONTRIBUTING.md) has the rules of the commits, and
the other checks.

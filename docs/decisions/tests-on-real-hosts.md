# Test on real machines, and only what changed

## Context

Some roles change the kernel, the firewall or SSH, which only a real machine shows. Later, running
every test for each change became slow.

## Choice

The tests run on a virtual machine: the runner of GitHub, or the development VM. Each role and
each component has its own runner.

For a pull request, multicz says which parts changed and what ships them, and a script,
`scripts/changed-tests.py`, reads in the tests of the roles and of the components what they use. Only
what the change needs is tested. `main` does the same before a release, with what changed since the
last one. The ci tests everything once a week: a download can disappear, or a vulnerability be
published, without any change here.

## Consequences

- There is no list to keep: a new test is found by itself.
- A file that the script does not know runs every test: it may test too much, never too little.
- These tests use their own values. The ones of `inventories/` are compared with the roles by
  `tests/environments/`, which needs no host: it cannot see what only the host refuses.
- Each push to a pull request gets its own result: a newer one does not cancel it, which takes more
  time of the runners.
- The runner of GitHub has Ubuntu 24.04, and the server 26.04: the VM covers the difference.
- A new cluster does not show everything: memory limits that were too small only appeared in
  production.

Pull requests: [#30](https://github.com/goabonga/vps/pull/30), [#64](https://github.com/goabonga/vps/pull/64), [#69](https://github.com/goabonga/vps/pull/69), [#91](https://github.com/goabonga/vps/pull/91).

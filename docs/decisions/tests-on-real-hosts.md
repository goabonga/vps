# Test on real machines, and only what changed

## Context

Some roles change the kernel, the firewall or SSH, which only a real machine shows. Later, running
every test for each change became slow.

## Choice

The tests run on a virtual machine: the runner of GitHub, or the development VM. Each role and
each component has its own runner.

Everything that is tested is a component of multicz, with the files that its tests use. When its jobs
succeed on `main`, the fingerprint of these files is recorded. On a pull request and on `main`,
`multicz changed` names the components whose fingerprint is another one, and only these are tested. The ci
tests everything once a week: a download can disappear, or a vulnerability be published, without any
change here.

## Consequences

- There is no list to keep by hand: `scripts/test-components.py` reads in the tests what they use, and
  writes the components. A test fails when they are not up to date.
- A file that belongs to no test makes the ci fail: somebody must say what tests it.
- What failed on `main` is tested again by the next run, and by the pull requests. What passed is not, even
  in a run that failed.
- The content counts, not the commits: a change that is undone tests nothing.
- The record is one ref of the repository, `refs/multicz/verified`, that no list of branches or tags shows.
  Without it, everything is tested. Only `main` writes it: a pull request reads it.
- These tests use their own values. The ones of `inventories/` are compared with the roles by
  `tests/environments/`, which needs no host: it cannot see what only the host refuses.
- Each push to a pull request gets its own result: a newer one does not cancel it, which takes more
  time of the runners.
- The runner of GitHub has Ubuntu 24.04, and the server 26.04: the VM covers the difference.
- A new cluster does not show everything: memory limits that were too small only appeared in
  production.

Pull requests: [#30](https://github.com/goabonga/vps/pull/30), [#64](https://github.com/goabonga/vps/pull/64), [#69](https://github.com/goabonga/vps/pull/69), [#91](https://github.com/goabonga/vps/pull/91).

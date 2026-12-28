# Contributing to vps

Thanks for taking the time to contribute. This is the short version of how to
propose a change.

## Development setup

```sh
git clone git@github.com:goabonga/vps.git
cd vps
uv sync
```

## Commit messages

Commits follow [Conventional Commits](https://www.conventionalcommits.org/)
and are limited to a subject: no body, no footer, no `Co-Authored-By`
trailer. A scope is a module listed in "Commit scopes" below; `feat`, `fix`, `docs` and
`ci` commits carry one. Keep each commit to one logical change that can be
reverted on its own.

## Commit scopes

A scope is a module, in kebab-case. Only these exist, and `feat`, `fix`, `docs` and
`ci` commits carry one; `chore` and the others usually omit it.

### General

- `project`: the project files themselves (`README.md`, `CONTRIBUTING.md`,
  `SECURITY.md`): creating them or changing how they are organized.
  Documenting a module carries the scope of that module.
- `site`: the documentation site (`docs/`, `zensical.toml` and
  `scripts/docs-reference.py`). A change that only documents one module may carry the
  scope of this module.
- `collection`: what else the `goabonga.vps` collection ships
  (`playbooks/`, `galaxy.yml`, `meta/`).
- `release`: versioning and releases (`multicz.toml`, the release
  workflow, the changelogs).
- `signatures`: signed commits and their checks (the `signatures` and
  `resign` workflows, `scripts/main-state.sh`, `.github/actions/signing-key/`).
- `ansible`: the plan and apply workflows of the Ansible deployment and what they need to run.
- `terragrunt`: the plan and apply workflows of the Terragrunt deployment, the
  one that proposes the updates of its providers, and what they need to run.
- `github`: the GitHub repository settings, the ci and main workflows, and what several
  workflows share (`.github/rulesets/`, `.github/policies/`, `.github/environments/`, `.github/actions/`, branch
  protection, `ci.yml`, `main.yml`, `runbook.yml`, the scripts that they run and their tests in `tests/ci/`,
  the settings of the security checks).

### Environments

- `inventory`: `ansible.cfg` and what every environment shares.
- `production`: `inventories/production/` (hosts, variables, the
  collection it pins) and `infra/configs/production/` (the settings of its
  infrastructure).
- `development`: `inventories/development/` and the script creating its
  local VM.

### Cluster

- `kubernetes`: the `kubernetes/` directory, which Flux applies in the clusters, its plan and
  apply workflows, the one that proposes the updates of its components, what they need to
  run, and the tests in `tests/kubernetes/`.

### Application

- `application`: what the services of `application/` share: the workspace, its tools, its
  documentation, and the workflow that proposes the updates of its images.
- `api`: the HTTP API (`application/api/`, without its chart).
- `chart-api`: the Helm chart of the api (`application/api/charts/`).
- `auth`: the accounts of the applications, an OpenID provider (`application/auth/`, without its
  chart).
- `chart-auth`: the Helm chart of auth (`application/auth/charts/`).
- `bdd`: the database of the application, its models and its migrations (`application/bdd/`,
  without its chart).
- `chart-bdd`: the Helm chart that runs the migrations (`application/bdd/charts/`).
- `web`: the web app (`application/web/`), which the image of the ssr embeds.
- `ssr`: the server that renders the page of the web app (`application/ssr/`, without its
  chart).
- `chart-ssr`: the Helm chart of the ssr (`application/ssr/charts/`).
- `run`: the background worker (`application/run/`, without its chart).
- `chart-run`: the Helm chart of the worker (`application/run/charts/`).

### Infrastructure

- `infra`: the `infra/` directory: the Terragrunt wiring (`infra/ovh/`), the
  Terraform modules (`infra/modules/`) and the tooling around them. The settings
  of an environment (`infra/configs/<env>/`) carry the scope of that
  environment.
- `vps`: the `vps` Terraform module (`infra/modules/vps/`, its tests and its
  documentation).
- `bootstrap`: the state storage created before everything else
  (`infra/bootstrap/`, `infra/modules/bootstrap/` and its script).

### Roles

- `version`: the `version` role (`roles/version/` and its line in
  `playbooks/site.yml`).
- `sysctl`: the `sysctl` role (`roles/sysctl/`, its tests in `tests/sysctl/` and
  its line in `playbooks/site.yml`).
- `ssh`: the `ssh` role (`roles/ssh/`, its tests in `tests/ssh/` and its line in
  `playbooks/site.yml`).
- `firewall`: the `firewall` role (`roles/firewall/`, its tests in `tests/firewall/`
  and its line in `playbooks/site.yml`).
- `dns`: the `dns` role (`roles/dns/`, its tests in `tests/dns/` and its line in
  `playbooks/site.yml`).
- `openvpn`: the `openvpn` role (`roles/openvpn/`, its tests in `tests/openvpn/` and
  its line in `playbooks/site.yml`).
- `k3s`: the `k3s` role (`roles/k3s/`, its tests in `tests/k3s/` and its line in
  `playbooks/site.yml`).
- `cilium`: the `cilium` role (`roles/cilium/`, its tests in `tests/cilium/` and its
  line in `playbooks/site.yml`).
- `flux`: the `flux` role (`roles/flux/`, its tests in `tests/flux/` and its line in
  `playbooks/site.yml`).

## Checking a change

Run the checks on the working tree, then try the change on the development VM
(see [Development](docs/start/development.md)) before proposing it:

```sh
uv run ansible-lint
scripts/install-collection.sh local
uv run ansible-playbook -i inventories/development --syntax-check goabonga.vps.site
uv run --only-group release multicz validate --strict
scripts/dev-vm.sh up
uv run ansible-playbook -i inventories/development goabonga.vps.site
uv run pytest --target development   # the tests of the roles
```

The tests of a role are in `tests/<role>/test_<role>.py`, with pytest and
testinfra: they run the role on a real kernel, look at the host, and put back what
they changed. Add the path of a test file, or `-k <words>`, to run only some. They
live outside of the roles: the collection does not ship them.

The ci runs each role on its own runner, a virtual
machine that the tests may change. The check `ansible / passed` sums them up, and
`kubernetes / passed` the ones of the components, so the branch
protection never changes. A role or a component with tests has a job of its own in
`.github/workflows/ansible.yml` or `kubernetes.yml`, by its name: add it there, with the job `passed`
that needs it. The `lint` check fails when it is missing.

These tests use their own values, never the ones of `inventories/`. The `ansible / syntax` check looks at
those for every pull request, without a host: `tests/environments/` gives the values of each
environment to the checks of the roles, and refuses a variable that nothing reads, such as a
misspelt one. A value that only the host can refuse is found by the plan of the deployment. To run
them, with `origin/kubernetes/production` fetched:

```sh
uv run pytest tests/environments
```

A pull request only runs the tests that its files need: the ones of the changed role, and
the ones that use it (the tests of `cilium` also run `k3s` and `firewall`).
`main` does the same before a release, and the run of every week tests everything.

Everything that is tested is a component of multicz, in `multicz.tests.toml`: `test-<name>`. It has no
version. `multicz changed` names it when its files are not the ones that last passed on `main`. To see
what the commits of a branch run:

```sh
git fetch origin '+refs/multicz/verified:refs/multicz/verified'
uv run --only-group release scripts/changed-tests.py
```

A script writes this file: it reads in the tests what they use. After a new role, component,
service, chart or module, or when a test uses something else, run it again and commit the result
with the change. The `lint` check fails and names the missing lines when it was forgotten, and when a
file belongs to no test:

```sh
uv run --only-group release scripts/test-components.py
```

The `application` check sums up the tests of every service of `application/`, of its image, of
its chart, and of the services together. A new service with the same files needs no change in the
workflows.

The runs of a pull request are not cancelled by a new push: each commit gets its own result.

The checkers of the ci (`actionlint`, `zizmor`, `ruff`, `pip-audit`) are the `ci` dependency
group, locked in `uv.lock`. Run them with `uv run --only-group ci <tool>`, and update
them with `uv lock --upgrade-package <package>`.

## Security checks

| Check | What it looks for | When it fails | Exceptions |
| --- | --- | --- | --- |
| `lint` | ruff: unsafe calls in the scripts and the tests | on any finding | `pyproject.toml` |
| `workflows` | actionlint, zizmor: rights and injections in the workflows | on any finding | a comment on the line |
| `audit` | gitleaks: a secret in the history of the branch | on any finding | `.gitleaks.toml` |
| `audit` | pip-audit, npm: known vulnerabilities of the dependencies | on any finding | none |
| `audit` | Trivy: rights and settings of what Flux applies, of the charts, the Dockerfiles and the Terraform modules (`scripts/check-manifests.sh`) | from medium | `.trivyignore.yaml` |
| `application` | ruff: unsafe calls in the services | on any finding | `application/pyproject.toml` |
| `application` | Trivy: known vulnerabilities and secrets in the images | from high, when a fix exists | none |
| `application` | OWASP ZAP: the page and every route of the api | on a warning | `application/tests/zap/` |

Fix a finding rather than ignore it. An exception names what it is about, as narrowly as the tool
allows, and says why it is safe. A secret that was pushed is revoked first: removing it from the
history does not make it secret again.

## Documentation

The documentation is in `docs/`, built with [Zensical](https://zensical.org/docs/). Preview
it, then check that it builds without a warning nor a broken link:

```sh
uv run --only-group docs zensical serve
uv run --only-group docs zensical build --strict
```

Indent with 4 spaces what is inside of an item of a list, such as a block of code: with fewer, the
list is cut in two, and the build does not say it.

Some tables come from the sources (the variables of a role, the versions of a component,
the header of a script). They are between two comments, `BEGIN` and `END`: do not write
there by hand. After a change of the sources, write them again:

```sh
uv run --only-group docs scripts/docs-reference.py
```

## Adding a role

A role is its own scope, named after it (`feat(version): ...`). Each step is a
commit of its own, in this order:

1. `feat(<role>): add role <what it does>`: `roles/<role>/` only, with a
   default in `defaults/main.yml` for every variable the role owns. The
   commit also adds the scope to the "Roles" list of "Commit scopes". When the role
   downloads a program, a comment beside its version says where its updates are: see the
   header of `scripts/role-updates.py`, whose test fails without it.
2. `feat(<role>): apply role in the site playbook`.
3. `test(<role>): ...`: `tests/<role>/test_<role>.py`, when the role does more than a
   check in check mode can tell.
4. `docs(<role>): document the role`: its page in `docs/reference/roles/`, with its line in
   the table of `docs/reference/roles/index.md` and in `zensical.toml`.
5. `feat(development): configure the <role> role`: the values in
   `inventories/development/group_vars/all/<role>.yml`. Try the role on the
   development VM (see "Checking a change") before going further.
6. `feat(production): configure the <role> role`: the same in
   `inventories/production/group_vars/all/<role>.yml`.

An environment file is only added when the defaults of the role do not fit.
Versions, changelogs and the pinned collection are never edited by hand.

## Releases and deployments

Versions, tags, changelogs and releases are produced by the pipelines with
[multicz](https://goabonga.github.io/multicz/) from the commit messages: do
not bump a version or edit a changelog by hand. A change reaches the VPS only
through the deployment pull request the plan workflow opens; see
[Deploy](docs/operations/deploy.md).

## Pull requests

Every commit that reaches `main` must be signed. If a pull request fails the
`signatures` check, ask the owner to add the `resign` label: the pipeline
re-signs the commits. The `lint`, `workflows`, `audit` and `multicz` checks must pass too, with the one that
ends each part of the ci: `terraform / passed`, `ansible / passed`, `kubernetes / passed` and
`application / passed` (see [GitHub](docs/reference/github.md#protections)).

## Reporting bugs and asking for features

Please open a GitHub issue. For anything security-sensitive, follow
[SECURITY.md](SECURITY.md) instead of the public tracker.

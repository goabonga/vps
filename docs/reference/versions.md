# Versions

[multicz](https://goabonga.github.io/multicz/) gives each component its own version, tag
(`<component>-v<version>`) and changelog, from the Conventional Commits that touch its files.

`multicz.toml` holds the rules and the collection. Every other component is described next to its files, in
a `multicz.component.toml`.

<!-- BEGIN versions -->

| Component | Described in | Released | Follows | Publishes |
| --- | --- | --- | --- | --- |
| `collection` | [`multicz.toml`](https://github.com/goabonga/vps/blob/main/multicz.toml) | on `main` | nothing | nothing |
| `api` | [`application/api/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/api/multicz.component.toml) | on `main` | `bdd` | `ghcr.io/goabonga/vps-api:<version>` |
| `chart-api` | [`application/api/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/api/multicz.component.toml) | on `main` | `api` | `oci://ghcr.io/goabonga/charts/vps-api:<version>` |
| `auth` | [`application/auth/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/auth/multicz.component.toml) | on `main` | `bdd` | `ghcr.io/goabonga/vps-auth:<version>` |
| `chart-auth` | [`application/auth/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/auth/multicz.component.toml) | on `main` | `auth` | `oci://ghcr.io/goabonga/charts/vps-auth:<version>` |
| `bdd` | [`application/bdd/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/bdd/multicz.component.toml) | on `main` | nothing | `ghcr.io/goabonga/vps-bdd:<version>` |
| `chart-bdd` | [`application/bdd/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/bdd/multicz.component.toml) | on `main` | `bdd` | `oci://ghcr.io/goabonga/charts/vps-bdd:<version>` |
| `run` | [`application/run/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/run/multicz.component.toml) | on `main` | `bdd` | `ghcr.io/goabonga/vps-run:<version>` |
| `chart-run` | [`application/run/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/run/multicz.component.toml) | on `main` | `run` | `oci://ghcr.io/goabonga/charts/vps-run:<version>` |
| `ssr` | [`application/ssr/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/ssr/multicz.component.toml) | on `main` | `web` | `ghcr.io/goabonga/vps-ssr:<version>` |
| `chart-ssr` | [`application/ssr/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/ssr/multicz.component.toml) | on `main` | `ssr` | `oci://ghcr.io/goabonga/charts/vps-ssr:<version>` |
| `web` | [`application/web/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/application/web/multicz.component.toml) | on `main` | nothing | nothing |
| `infra` | [`infra/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/infra/multicz.component.toml) | on `main` | nothing | nothing |
| `module-vps` | [`infra/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/infra/multicz.component.toml) | on `main` | nothing | nothing |
| `module-bootstrap` | [`infra/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/infra/multicz.component.toml) | on `main` | nothing | nothing |
| `terragrunt-production` | [`infra/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/infra/multicz.component.toml) | after an apply that worked | `infra`, `module-vps` | nothing |
| `ansible-production` | [`inventories/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/inventories/multicz.component.toml) | after an apply that worked | `collection` | nothing |
| `kubernetes` | [`kubernetes/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/kubernetes/multicz.component.toml) | on `main` | nothing | nothing |
| `kubernetes-production` | [`kubernetes/multicz.component.toml`](https://github.com/goabonga/vps/blob/main/kubernetes/multicz.component.toml) | after an apply that worked | `kubernetes` | nothing |

<!-- END -->

- A component that **follows** another one is concerned by its changes too: a release of the web app releases
  the ssr, which embeds it, then the chart of the ssr, which deploys it.
- What is released on `main` is a library. What is released after an apply is
  [the state of an environment](../decisions/deployed-state.md): its changelog lists what was shipped.
- The components of [`multicz.tests.toml`](https://github.com/goabonga/vps/blob/main/multicz.tests.toml),
  `test-<name>`, are not in this table: they are [what the ci tests](../decisions/tests-on-real-hosts.md), and
  have no version.
- `feat` gives a minor version, `fix`, `perf` and `revert` a patch. `docs`, `test`, `ci`, `chore` and the
  others give none.

## What multicz decides

The pipelines ask it what changed, instead of keeping lists of paths:

| Question | Asked by | Since |
| --- | --- | --- |
| What must a pull request or `main` test? | `scripts/changed-tests.py` | the files that last passed on `main` |
| What must be released, built and published? | the workflow `release` | the last release of each component |
| Which plans must start? | `scripts/pending-plans.sh` | the branch that says what is deployed |

A file belongs to the component that ships it, and to each test that uses it. A role belongs to `collection`,
to its own test, and to the ones of the roles and components that need it.

```sh
uv run --only-group release multicz plan                        # the next versions
uv run --only-group release multicz changed                     # what must be tested, and released
uv run --only-group release multicz config                      # the whole configuration
```

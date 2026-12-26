# Tools

[uv](https://docs.astral.sh/uv/) installs all the Python tools at the versions of `uv.lock`: Ansible,
ansible-lint, pytest, multicz, the checkers of the ci and Zensical. `uv run <tool>` is enough, there is
nothing to activate.

| Tool | Needed for |
| --- | --- |
| git, uv | everything |
| libvirt, KVM, `xorriso`, `curl` | the development VM |
| `kubectl` | `scripts/kubernetes-render.py`, `scripts/step-ca.py` and `scripts/openbao.py` without ssh |
| [OpenTofu](https://opentofu.org), [Terragrunt](https://terragrunt.gruntwork.io), `jq` | `infra/` |
| [terraform-docs](https://terraform-docs.io) | the tables of the modules |
| [gh](https://cli.github.com) | the environments, the rulesets and the secrets of GitHub |
| [step](https://smallstep.com/docs/step-cli/installation) | the internal authority |
| node, `make`, docker, helm | the application |
| Chrome or Chromium | the tests of the services together |
| `gpg`, `ssh-keygen`, and [pass](https://www.passwordstore.org) for a copy in it | `scripts/local-secrets.py` |
| [Trivy](https://trivy.dev), `kubectl`, helm | `scripts/check-manifests.sh`, and the scan of the images |

The exact versions of OpenTofu, Terragrunt, terraform-docs and Trivy are the ones that the ci installs, in
`.github/workflows/ci.yml` and `.github/actions/`.

Commits must be signed: set `user.signingkey` in Git, and add the public key to your GitHub account.

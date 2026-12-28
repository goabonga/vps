# GitHub

What the pipelines need on GitHub: environments, secrets, variables, branches and protections.
[How a change reaches production](../operations/deploy.md) tells what they do with it.

## Workflows

The header of each file tells what it does.

<!-- BEGIN workflows -->

| Workflow | Starts on |
| --- | --- |
| [`.github/workflows/ansible-apply.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/ansible-apply.yml) | a push to `ansible/*` |
| [`.github/workflows/ansible-plan.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/ansible-plan.yml) | on demand; every week |
| [`.github/workflows/ansible.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/ansible.yml) | called by `ci` |
| [`.github/workflows/application.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/application.yml) | called by `ci` |
| [`.github/workflows/ci.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/ci.yml) | a pull request to `main`; called by `main`; every week |
| [`.github/workflows/host.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/host.yml) | called by `ansible`, `kubernetes` |
| [`.github/workflows/image-updates.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/image-updates.yml) | every day; on demand; a pull request to `main` |
| [`.github/workflows/kubernetes-apply.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/kubernetes-apply.yml) | a push to `kubernetes/*` |
| [`.github/workflows/kubernetes-plan.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/kubernetes-plan.yml) | on demand |
| [`.github/workflows/kubernetes-updates.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/kubernetes-updates.yml) | every week; on demand; a pull request to `main` |
| [`.github/workflows/kubernetes.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/kubernetes.yml) | called by `ci` |
| [`.github/workflows/main.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/main.yml) | a push to `main` |
| [`.github/workflows/provider-updates.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/provider-updates.yml) | every week; on demand; a pull request to `main` |
| [`.github/workflows/release.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/release.yml) | called by `main` |
| [`.github/workflows/resign.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/resign.yml) | a pull request to `main` that gets a label |
| [`.github/workflows/role-updates.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/role-updates.yml) | every week; on demand; a pull request to `main` |
| [`.github/workflows/runbook.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/runbook.yml) | on demand |
| [`.github/workflows/service.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/service.yml) | called by `application` |
| [`.github/workflows/signatures.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/signatures.yml) | a pull request to `main` |
| [`.github/workflows/terraform.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/terraform.yml) | called by `ci` |
| [`.github/workflows/terragrunt-apply.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/terragrunt-apply.yml) | a push to `terragrunt/*` |
| [`.github/workflows/terragrunt-plan.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/terragrunt-plan.yml) | on demand; every week |
| [`.github/workflows/token.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/token.yml) | every day; on demand |
| [`.github/workflows/web.yml`](https://github.com/goabonga/vps/blob/main/.github/workflows/web.yml) | called by `application` |

<!-- END -->

`ci` chooses what to test, checks what the whole repository shares, and calls a workflow for each part:

| Part | What it does |
| --- | --- |
| `terraform` | the format and the documentation of `infra/`, then the tests of its modules |
| `ansible` | ansible-lint, the playbooks, the values of the environments and the collection, then the roles |
| `kubernetes` | each component on a cluster of its own, and the whole of `kubernetes/` as Flux applies it |
| `application` | each service: checks, tests, image. Then all of them together |

They run one after the other, in this order: a part only starts when the previous one passed, and does nothing
when nothing of it changed. It is one run: a job can take what another one made, as the image of the ssr takes the
build of the web app. Each part ends with a job `passed`, the only one of the part that `main` requires.

*On demand* is by hand, or by another workflow: `main` starts the plans that have something to deploy,
and an apply that refuses a plan starts it again.

The steps that several workflows share are local actions:

<!-- BEGIN actions -->

| Action | What it does | Used by |
| --- | --- | --- |
| [`.github/actions/setup-cosign`](https://github.com/goabonga/vps/blob/main/.github/actions/setup-cosign) | Installs a pinned cosign release after checking its checksum. | `image-updates` |
| [`.github/actions/setup-pass`](https://github.com/goabonga/vps/blob/main/.github/actions/setup-pass) | Installs a pinned pass release after checking its checksum. | `ci` |
| [`.github/actions/setup-terraform-docs`](https://github.com/goabonga/vps/blob/main/.github/actions/setup-terraform-docs) | Installs a pinned terraform-docs release after checking its checksum. | `provider-updates`, `terraform` |
| [`.github/actions/setup-terragrunt`](https://github.com/goabonga/vps/blob/main/.github/actions/setup-terragrunt) | Installs a pinned Terragrunt release after checking its checksum. | `provider-updates`, `terraform`, `terragrunt-apply`, `terragrunt-plan` |
| [`.github/actions/setup-trivy`](https://github.com/goabonga/vps/blob/main/.github/actions/setup-trivy) | Installs a pinned Trivy release after checking its checksum. | `ci`, `image-updates`, `kubernetes-updates`, `release`, `service` |
| [`.github/actions/signing-key`](https://github.com/goabonga/vps/blob/main/.github/actions/signing-key) | Imports and unlocks the GPG key of the pipelines, and sets git to sign with it. | `ansible-apply`, `image-updates`, `kubernetes-apply`, `kubernetes-updates`, `main`, `provider-updates`, `release`, `role-updates`, `runbook`, `terragrunt-apply` |
| [`.github/actions/ssh`](https://github.com/goabonga/vps/blob/main/.github/actions/ssh) | Writes the SSH key of the VPS and the host key that it must have. | `ansible-apply`, `ansible-plan`, `kubernetes-apply`, `runbook` |
| [`.github/actions/test-images`](https://github.com/goabonga/vps/blob/main/.github/actions/test-images) | Builds the images of the application, tests them, and scans them. | `application`, `image-updates`, `service` |

<!-- END -->

## Environments

Each environment is a file of `.github/environments/`: the branches that may use it, and who must
approve its jobs.

<!-- BEGIN environments -->

| GitHub environment | Branches that may use it | Who approves its jobs |
| --- | --- | --- |
| `ansible-production-apply` | `ansible/*` | the owner |
| `ansible-production-plan` | `main` | nobody |
| `kubernetes-production-apply` | `kubernetes/*` | the owner |
| `runbooks-production` | `main` | the owner |
| `terragrunt-production-apply` | `terragrunt/*` | the owner |
| `terragrunt-production-plan` | `main` | nobody |

<!-- END -->

Create or update them before adding their secrets, which stay manual. The second command changes
nothing when all is up to date:

```sh
scripts/apply-environments.sh --check   # only show the differences
scripts/apply-environments.sh
```

## Secrets

| Secret | Where | What it is |
| --- | --- | --- |
| `GH_PAT` | the repository | a personal access token that can write contents, pull requests, issues and workflows |
| `GPG_PRIVATE_KEY`, `GPG_PASSPHRASE` | the repository | the key that signs the commits of the pipelines |
| `ALERT_APP_PRIVATE_KEY` | the repository, optional | the key of a GitHub App that opens the issue about the token |
| `VPS_HOST`, `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS` | `ansible-production-plan`, `ansible-production-apply`, `kubernetes-production-apply`, `runbooks-production` | the address of the server, the key to connect, and the key that it must show |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | the plan and apply environments of Ansible and Terragrunt | the access of this pipeline to the bucket |
| `OVH_CLIENT_ID`, `OVH_CLIENT_SECRET` | the plan and apply environments of Terragrunt | the service account of this pipeline at OVHcloud |

- **The GPG key is required.** The pipelines stop without it: `main` and the branches of the
  deployments refuse commits without a signature, and Flux refuses the ones that this key did not
  sign. The e-mail of the commits must be one of its uids, and its public half must be in the GitHub
  account of the owner. `inventories/signing-key.asc` is this public half, for Flux.
- `VPS_KNOWN_HOSTS` is the line that `ssh-keyscan -t ed25519 <server>` prints. Compare its
  fingerprint with the one that the server shows itself:
  `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Change it when the server is reinstalled: the
  pipelines refuse any other key.
- The `AWS_*` and `OVH_*` secrets are written by `infra/scripts/push-secrets.sh`. Without them, a plan
  of Ansible still runs, but its output is not stored and nothing can be applied.
- The workflow `token` checks `GH_PAT` every day. It opens an issue when the token is missing,
  refused, or expires within 14 days.

## Variables

| Variable | What it is |
| --- | --- |
| `DEPLOY_ASSIGNEE` | who the deployment issues and pull requests are assigned to, the owner of `GH_PAT` by default |
| `DEPLOY_REVIEWER` | who is asked to review them, the assignee by default. GitHub refuses the author of the pull request |
| `RUNBOOK_OPERATORS` | who may [run a runbook](../operations/run-a-runbook.md), besides the owner: logins, separated by commas. Optional |
| `ALERT_APP_CLIENT_ID` | the client id of the GitHub App, optional |

The App must be installed on this repository only, with the permission to write issues and no
webhook. Without it, the issue about the token is opened by `github-actions[bot]`.

## Branches

| Branch | Holds | First created |
| --- | --- | --- |
| `main` | the wanted state | |
| `terragrunt/<env>` | what Terragrunt applied | at the first commit of the repository |
| `ansible/<env>` | what Ansible applied | at the first commit of the repository |
| `kubernetes/<env>` | what Flux applies | at a release `kubernetes-v*` |

Nobody pushes to the last three by hand afterwards. Starting at the first commit makes the first deployment
appear as a pull request:

```sh
root="$(git rev-list --max-parents=0 main)"
git push origin "$root:refs/heads/terragrunt/<env>" "$root:refs/heads/ansible/<env>"
git push origin 'kubernetes-v<version>^{commit}:refs/heads/kubernetes/<env>'
```

## Protections

The rulesets of `.github/rulesets/` are applied with `scripts/apply-rulesets.sh`:

- `main` needs a pull request, the checks of the ci and signed commits;
- the branches of the deployments need a pull request and signed commits;
- nobody can delete them nor force a push, but the administrators, whose token the
  pipelines use;
- no ruleset asks for an approval of a pull request. What protects production is the approval of
  the GitHub environments of the applies.

The same script applies the policies of GitHub Actions, in `.github/policies/`. GitHub refuses the event
`pull_request_target` in a public repository, as it gives the secrets to a run that a pull request starts. The policy
`resign` allows it for the workflow `resign` only, and only when the owner starts it.

### Unsigned commits

- **In a pull request**, the check `signatures` fails. The owner can add the label `resign`: the workflow
  puts the branch on `main`, signs every commit with the key of the pipelines, and pushes the result.
- **On `main`**, after a *Rebase and merge*, the job `sign` of the workflow `main` signs the commits again
  and moves the branch. The hashes change, so pull again. [Why](../decisions/signed-commits.md).

# vps

This repository deploys and runs one small server at OVHcloud (4 vCPU, 8 GB): its resources, its system, a
Kubernetes cluster, and an application. Everything is described in Git, and nothing reaches production
without a review.

```mermaid
flowchart LR
  dev["pull request"] --> main["main<br>signed commits"]
  main --> plan["plans"]
  plan -- "merge,<br>then approval" --> tofu["OpenTofu<br>infra/"]
  plan -- "merge,<br>then approval" --> ansible["Ansible<br>roles/"]
  plan -- "merge,<br>then approval" --> flux["Flux<br>kubernetes/"]
  tofu --> ovh["OVHcloud:<br>server, storage"]
  ansible --> host["System:<br>SSH, firewall, VPN, k3s"]
  flux --> cluster["Cluster:<br>gateway, certificates, data,<br>secrets, monitoring, application"]
  ovh --- host --- cluster
```

## Where to start

| You are | Read |
| --- | --- |
| new here | [Architecture](architecture/index.md), then the [decisions](decisions/index.md) |
| the operator | [Operations](operations/index.md): deploy, repair, add, rotate, back up |
| woken up by a problem | [Runbooks](runbooks/index.md), or the [PRA](continuity/disaster-recovery.md) when the server is lost |
| about to change something | [Development](start/development.md), then [Add to the project](operations/extend.md) |
| building your own | [First deployment](start/first-deployment.md) |
| looking for one variable, version or script | [Reference](reference/index.md) |

Read also what is [missing today](limits.md): only PostgreSQL and OpenBao are copied, the alerts wait for a mail server, and nothing
watches the server from outside.

## What is where

| Directory | Holds |
| --- | --- |
| `infra/` | the resources at OVHcloud, with OpenTofu and Terragrunt |
| `roles/`, `playbooks/`, `inventories/` | the Ansible collection `goabonga.vps`, and the settings of each environment |
| `kubernetes/` | what Flux runs in the cluster |
| `application/` | the api, the page, the worker and the migrations of their database |
| `isms/` | the documents that manage the security: risks, policies, controls |
| `scripts/` | the tools of the pipelines and of the owner |
| `tests/` | the tests of the roles, of the components and of the ci |
| `.github/` | the workflows, the environments and the rulesets |
| `docs/` | this site |

## Read this site on your computer

```sh
uv run --only-group docs zensical serve
```

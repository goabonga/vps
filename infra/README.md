# infra
| version 0.3.0

The OVHcloud resources, managed with Terragrunt and OpenTofu: the server, its reverse DNS, and
the storage of the states. The Ansible part of the repository configures the server itself.

## Layout

```
configs/<env>/config.yaml   # values of an environment (ENV, default: production)
configs/<env>/CHANGELOG.md  # what each deployment of the environment shipped
modules/bootstrap/          # Terraform module: S3 user, policy and state bucket
modules/vps/                # Terraform module around ovh_vps
bootstrap/terragrunt.hcl    # standalone unit: state storage (project, user, bucket)
ovh/root.hcl                # root: ovh provider, S3 backend (OVHcloud Object Storage)
ovh/vps/terragrunt.hcl      # the VPS unit
scripts/                    # the bootstrap, the credentials, the digest of a plan
Makefile                    # the checks and the tables of the modules
```

## Checks

```sh
make fmt-check   # tofu fmt and terragrunt hcl format
make test        # tofu test of every module, with a mocked provider: no credential
make docs-check  # the tables of the READMEs of the modules, with terraform-docs
```

The `ci` workflow runs the three.

## Credentials

They are in `infra/.env`, which Git ignores: see
[OVHcloud](../docs/operations/ovhcloud.md#the-credentials). It also tells how to give the pipelines
their accesses, and how to renew all of them.

## Bootstrapping the state storage

See [Create the storage of the states](../docs/operations/ovhcloud.md#create-the-storage-of-the-states).

## Importing the existing VPS

See [Import an existing server](../docs/operations/ovhcloud.md#import-an-existing-server).

## Deployment

A plan opens a pull request into `terragrunt/<env>`, whose merge starts the apply, once approved: see
[Deploy](../docs/operations/deploy.md). The branch and the environments are created as
[GitHub](../docs/reference/github.md) says.

Each part has its own version, from Conventional Commits: `infra` (its version is at the top of this
file), each module, and `terragrunt-<env>`, which only changes after an apply that worked.

# Terraform modules

The resources at OVHcloud are two modules of `infra/modules/`, called by Terragrunt units. The
tables of variables and outputs are in the README of each module, written by terraform-docs.

| Module | Called by | Who applies it | Variables |
| --- | --- | --- | --- |
| `vps` | `infra/ovh/vps/terragrunt.hcl` | the pipelines | [README](https://github.com/goabonga/vps/blob/main/infra/modules/vps/README.md) |
| `bootstrap` | `infra/bootstrap/terragrunt.hcl` | the owner, with `infra/scripts/bootstrap.sh` | [README](https://github.com/goabonga/vps/blob/main/infra/modules/bootstrap/README.md) |

The values of an environment are in `infra/configs/<env>/config.yaml`, one section per module.

## vps

The server and the reverse DNS of its addresses. The keys under `vps:` go to the module as they
are. A variable that the file does not have is left alone.

- The server is protected with `prevent_destroy`: destroying the resource would end the OVHcloud
  service.
- **`image_id` reinstalls the server** when it is set or changed.
- `plan`, `plan_option`, `ovh_subsidiary`, `public_ssh_key` and `do_not_send_password` only
  matter when a server is ordered. They are ignored afterwards.

## bootstrap

What the other unit needs to store its state: a user of the Public Cloud project with its S3
credentials, the versioned bucket, a service account for the daily runs, and one access per
pipeline (`ci_access`), limited to what its workflow needs. It also creates the
[storage of the backups](../operations/ovhcloud.md#create-the-storage-of-the-backups), when `backup`
describes it.

It cannot use the bucket before it creates it. So it is applied once with a local state, which the
script then moves into the bucket. The pipelines never run it, and none of their credentials can
read its state.

## Checks

From the root of the repository:

```sh
make -C infra fmt-check    # the format of the modules and of the Terragrunt files
make -C infra test         # the tests of the modules, with a mocked provider: no credential
make -C infra docs-check   # the tables of the READMEs, with terraform-docs
```

`make -C infra docs` writes these tables again after a change of the variables.

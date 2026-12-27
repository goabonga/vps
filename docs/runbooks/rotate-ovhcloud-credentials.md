# Rotate the OVHcloud credentials

**First: leaked? Delete the credential in the control panel before you make another one. The site does not need any of
them to run.**

| | |
| --- | --- |
| Identifier | `RB-rotate-ovhcloud-credentials` |
| Use it when | a credential leaked, a computer is lost, or once a year: they have no end |
| Who, access | the owner, with the administrator login of OVHcloud and its second factor |
| Pipeline | by hand: it needs the administrator token |
| Impact | none for the visitors. Without them, no plan nor apply of Ansible and Terragrunt |
| Duration | one hour, estimated |
| Last verified | never: the procedure says so |

## Check first

| Credential | Where it is used | What it opens |
| --- | --- | --- |
| `infra/.env`, `AWS_*` | your computer | every state, **so the credentials of every pipeline** |
| `infra/.env`, `OVH_CLIENT_*` | your computer | the servers and the addresses of the account |
| `AWS_*` of a GitHub environment | one pipeline | [what this pipeline needs](../operations/ovhcloud.md#the-accesses-of-the-pipelines) |
| `OVH_CLIENT_*` of a GitHub environment | one pipeline of Terragrunt | the same |

If the first one leaked, replace **all of them**. The bucket keeps the previous versions of the states, which hold the
previous credentials: they must be deleted at OVHcloud, not only forgotten.

## Steps

1. Get [an administrator token](../operations/ovhcloud.md#an-administrator-token), which lasts an hour.
2. Follow [Renew the credentials](../operations/ovhcloud.md#renew-the-credentials): the ones of the pipelines, then the
   ones of `.env`.
3. [Make a new copy](../operations/local-secrets.md) of `infra/.env` for your safe place, and delete the old one.

## It worked when

- `scripts/push-secrets.sh --check`, from `infra/`, lists the secrets of the four environments.
- `gh workflow run terragrunt-plan` and `gh workflow run ansible-plan` are successes.
- `terragrunt plan`, from `infra/ovh/vps/`, works on your computer.

## Go back

An S3 credential that is deleted does not come back: make another one.

## If it fails

Without any access to the bucket, make a temporary S3 credential in the console of the API, as the last part of
[Renew the credentials](../operations/ovhcloud.md#renew-the-credentials) shows.

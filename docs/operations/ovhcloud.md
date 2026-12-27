# OVHcloud

The server and the storage of the states are described in `infra/`. The commands of this page are run from
this directory, but where they say otherwise.

## The credentials

They are in `infra/.env`, which Git ignores:

```sh
cp .env.example .env
$EDITOR .env
chmod 600 .env
source scripts/env.sh
```

| Variable | Usage |
| --- | --- |
| `OVH_CLIENT_ID`, `OVH_CLIENT_SECRET` | API of OVHcloud: the service account of the daily runs, written by the bootstrap |
| `OVH_ACCESS_TOKEN` | API: a token of about an hour, for the administrator, only for the bootstrap |
| `OVH_APPLICATION_KEY`, `OVH_APPLICATION_SECRET`, `OVH_CONSUMER_KEY` | API: classic keys, instead of the two above |
| `OVH_PROJECT_ID` | the Public Cloud project, only read by the bootstrap |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | the bucket of the states |

One method for the API is enough. The provider gets its own tokens from the service account.

These credentials can read every state, with the credentials of the pipelines in it. **They stay on your
computer and never go to GitHub.**

## An administrator token

The bootstrap creates identities and policies, so it needs an administrator access. Use a token that lasts
an hour rather than keys that stay:

1. In the control panel, create a service account: *Identity, Security & Operations*, *Identities*,
   *Service account*. Copy its `clientId` and its `clientSecret`, which cannot be read again.
2. Give it rights with an IAM policy: the project (`/cloud/project/*`), the OAuth2 clients, the IAM
   policies, and a read access to the account. A broad policy, deleted once the bootstrap is done, is
   the simplest. The [console of the API](https://eu.api.ovh.com/console/) shows the actions that each
   route needs.
3. Ask for a token. This is the address for Europe, the one for Canada is
   `https://ca.ovh.com/auth/oauth2/token`:

    ```sh
    read -rs OVH_ADMIN_SECRET            # paste the clientSecret, nothing is shown
    OVH_ACCESS_TOKEN="$(printf 'grant_type=client_credentials&scope=all&client_id=%s&client_secret=%s' \
        '<clientId>' "$OVH_ADMIN_SECRET" |
      curl -s --request POST --data @- 'https://www.ovh.com/auth/oauth2/token' |
      jq -r .access_token)"
    export OVH_ACCESS_TOKEN
    unset OVH_ADMIN_SECRET
    ```

While this variable is set, the scripts ignore the other methods of `.env`. Run `unset OVH_ACCESS_TOKEN`
to go back to them.

Classic keys also work. The [form of OVHcloud](https://eu.api.ovh.com/createToken/) makes them.
To run the `vps` unit they need `GET /*`, `PUT /vps/*` and `POST /vps/*`. For the bootstrap they
need `GET /*`, then `POST`, `PUT` and `DELETE` on `/cloud/project/*`, and also `POST /me/api/oauth2/client`,
`PUT` and `DELETE` on `/me/api/oauth2/client/*`, `POST /iam/policy`, `PUT` and `DELETE` on
`/iam/policy/*`. A route with `/*` does not include the one without it.

## Create the storage of the states

Once, with the administrator token, and `OVH_PROJECT_ID` set to the id of an existing Public Cloud project:

```sh
scripts/bootstrap.sh
```

It creates the user, its S3 credentials, its policy, the versioned bucket and the service account of the
daily runs. It writes the new credentials in `.env`, moves its own state into the bucket, and removes the
local copy. The first part of its page in [Scripts](../reference/scripts.md#bootstrapsh) lists its
options.

- If the move is interrupted, `scripts/bootstrap.sh --migrate-only` goes on.
- The project can be ordered too, with `bootstrap.order_project` in the configuration. It needs a default
  payment method, and rights on `/order/*` and `/me/*`.
- To change something later: `scripts/bootstrap.sh --remote`, with an administrator token again.
- The names of the IAM actions in `bootstrap.iam_policies` come from the documentation of the provider. The
  console of the API shows the ones of each route.

### Adopt what exists

To keep a user, a policy or a bucket that exist already, import them before the first run, from
`infra/bootstrap/`, with `BOOTSTRAP_BACKEND=local`:

```sh
terragrunt import ovh_cloud_project_user.this <project_id>/<user_id>
terragrunt import ovh_cloud_project_user_s3_policy.this <project_id>/<user_id>
terragrunt import ovh_cloud_storage_object_bucket.this <project_id>/<REGION>_<bucket_name>
```

The region is in capital letters, such as `GRA_infra-ovh-tfstate`: the API refuses the name of the bucket
alone. An S3 credential cannot be imported, since its secret cannot be read: a new one is made.

### Do it by hand

The script is the normal way. The same thing in the control panel, for a storage without it:

1. *Public Cloud*, the project, *Users & Roles*: add a user with the role *Object Storage operator*.
2. Make its S3 keys in the Object Storage section, or with OpenStack. `access` and `secret` are
   `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. The secret is shown once. Never commit `openrc.sh`:

    ```sh
    uv tool install python-openstackclient
    source openrc.sh      # the OpenStack configuration file of the user
    openstack ec2 credentials create
    ```

3. Create an *S3 compatible API* container with the name and the region of `remote_state` in
   `configs/<env>/config.yaml`, and turn its versions on.
4. Give the user a policy, without which every access is refused. In `policy.json`:

    ```json
    {"Statement":[{"Sid":"tfstate","Effect":"Allow",
     "Action":["s3:GetObject","s3:PutObject","s3:DeleteObject","s3:ListBucket",
               "s3:GetBucketLocation","s3:ListBucketMultipartUploads",
               "s3:ListMultipartUploadParts","s3:AbortMultipartUpload"],
     "Resource":["arn:aws:s3:::<bucket>","arn:aws:s3:::<bucket>/*"]}]}
    ```

    Send it with `POST /cloud/project/{serviceName}/user/{userId}/policy`, in the console of the API. The
    body is what `jq -n --rawfile p policy.json '{policy: $p}'` prints.

To check the access:

```sh
source scripts/env.sh
aws s3 ls s3://<bucket> --endpoint-url https://s3.gra.io.cloud.ovh.net --region gra
```

## The accesses of the pipelines

`bootstrap.ci_access`, in `configs/<env>/config.yaml`, gives each GitHub environment its own credentials:

| GitHub environment | State of the server | Stored plans | API of OVHcloud |
| --- | --- | --- | --- |
| `ansible-<env>-plan` | none | writes its own | none |
| `ansible-<env>-apply` | none | reads the ones of Ansible | none |
| `terragrunt-<env>-plan` | read | writes its own | read |
| `terragrunt-<env>-apply` | read, write and unlock | reads the ones of Terragrunt | the servers and the addresses |

Another project can keep its states in the same bucket, under its own name. Its accesses name their `repository`, and
their secrets go there. They cannot read the states of the servers, but they see the names of the objects of the bucket:

| GitHub environment of [`hf-models`](https://github.com/goabonga/hf-models) | States under `hf-models/production/` |
| --- | --- |
| `hub-production-plan` | read. It cannot take the lock: plan with `-lock=false` |
| `hub-production-apply` | read, write and unlock |

The plans of the pipelines are under `plans/` in the bucket, which deletes them after
`bootstrap.plans_retention_days` days, 7 today.

After a change of the accesses or of this delay, with the administrator token:

```sh
scripts/bootstrap.sh --remote       # creates the accesses
scripts/push-secrets.sh --check     # lists the secrets to write
scripts/push-secrets.sh             # writes them, without showing them
```

## Create the storage of the backups

`bootstrap.backup`, in `configs/<env>/config.yaml`, describes it. Like the storage of the states, only you
create it: no pipeline has a right on it. **It costs money**, see [below](#what-the-backups-cost). With an
administrator token:

```sh
scripts/bootstrap.sh --remote
```

It shows what it would create and asks before doing it: for each name of `retention_days` a private,
encrypted and versioned bucket, and the credentials.

| Credential | What it may do |
| --- | --- |
| one for each of `writers` | add copies under its own name. Not list, read, nor delete |
| `restore` | list and read every copy |

The buckets belong to a user without any credential, since OVHcloud gives every right to the owner of a
bucket. Object lock keeps each version of a copy for `retention_days`: sending another file under the same
name hides the first one, which can still be read. The mode is *governance*: an administrator of the
OVHcloud account can still remove a copy before its time.

Created in production on 26 December 2026. `scripts/backup.py init` then checked, against OVHcloud, that the
accesses of the writers can add a copy, and neither read nor remove one. The rights come from
[its documentation](https://docs.ovhcloud.com/en/guides/storage-and-backup/object-storage/s3-identity-and-access-management).

The credentials are in the output `backup` of the state, which the credentials of `infra/.env` can read.
From `infra/bootstrap/`, this only shows the names of the buckets:

```sh
source ../scripts/env.sh
BOOTSTRAP_BACKEND=s3 terragrunt output -json backup | jq .buckets
```

### What the backups cost

On 24 December 2026, the [public price](https://www.ovhcloud.com/en-ie/public-cloud/prices/) of the class
*Standard* in one zone is €0.0070956 per GiB and per month without tax, counted by GiB and by hour. The traffic
and the requests are free. An expired copy stays up to two more days: one day hidden, and the time that the
rules take to run.

| Size of a copy | Copies kept | Storage | Each month, without tax |
| --- | --- | --- | --- |
| less than 0.5 MiB, for each writer | 1 440 recent and 111 daily | about 1.5 GiB | about €0.02 |
| 1 GiB for one writer | the same | about 1 550 GiB | about €11 |

A lost credential of a writer cannot destroy anything, but it can send files that you pay for until they
expire. Watch the bill, and [renew it](#renew-the-credentials).

## Import an existing server

1. Fill in `configs/<env>/config.yaml`: the bucket, its region and its address, `vps.display_name`,
   `vps.netboot_mode`.
2. Import the server under its service name:

    ```sh
    source scripts/env.sh
    cd ovh/vps
    terragrunt import ovh_vps.this vps-xxxxxxxx.vps.ovh.net
    terragrunt plan
    ```

3. The plan should be empty, or nearly. If not, change the configuration to match the server.
   **Never go on with a plan that would replace the server.**

The other keys of the section `vps:` are the variables of the [module](../reference/modules.md#vps).

## Reverse DNS

`vps.reverse_dns` gives a name to an address of the server. OVHcloud refuses a name that does not already
lead to this address. An IPv6 address must be between quotes in the file. To import an existing one, from
`infra/ovh/vps/`:

```sh
terragrunt import 'ovh_ip_reverse.this["<ip>"]' '<ip>/32|<ip>'       # /128 for an IPv6 address
```

With classic keys, this needs `PUT`, `POST` and `DELETE` on `/ip/*`.

## Run Terragrunt by hand

The pipelines do it. To look at the plan from your computer:

```sh
source scripts/env.sh
cd ovh/vps
terragrunt plan
```

A run locks its state, so that two cannot write at once. See
[the messages](failures.md#terragrunt-messages) about it.

## Renew the credentials

**The ones of the pipelines**, with an administrator token, from `infra/`. Name the resources of the access
to replace. This is not verified:

```sh
source scripts/env.sh
cd bootstrap
BOOTSTRAP_BACKEND=s3 terragrunt apply \
  -replace='ovh_cloud_project_user_s3_credential.ci["<GitHub environment>"]'
cd ..
scripts/push-secrets.sh
```

**The ones of the backups**, in the same way, with
`-replace='ovh_cloud_project_user_s3_credential.backup["<writer>"]'`.

**The ones of `.env`.** The bootstrap writes its state with the S3 credential that it would replace, so it
needs another one meanwhile:

1. In the console of the API, create a temporary one for the user of the bootstrap (its output `user_id`)
   with `POST /cloud/project/{serviceName}/user/{userId}/s3Credentials`. Put it in `.env` as
   `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.
2. With an administrator token, from `infra/bootstrap/`:

    ```sh
    source ../scripts/env.sh
    BOOTSTRAP_BACKEND=s3 terragrunt apply \
      -replace=ovh_cloud_project_user_s3_credential.this \
      -replace='ovh_me_api_oauth2_client.this[0]'
    ```

3. From `infra/`, run `scripts/bootstrap.sh --write-env`: it writes the new credentials in `.env`.
4. Delete the temporary one with
   `DELETE /cloud/project/{serviceName}/user/{userId}/s3Credentials/{access}`.

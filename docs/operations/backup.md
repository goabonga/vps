# Backup and recovery

In production, PostgreSQL and OpenBao are copied every 5 minutes into two buckets of OVHcloud, in Gravelines. The
server is in Strasbourg. For another environment, see [Turn it on](#turn-it-on). Nothing else is
copied automatically: this page also says what a lost server would cost, and what to copy by hand.

## Keep a copy of these

| What | Where it is | If it is lost |
| --- | --- | --- |
| Root of the internal authority, and its password | `~/.local/share/goabonga-vps/step-ca/<env>/` and your password manager | a new authority: every service must trust a new root |
| Keys of OpenBao | `~/.local/share/goabonga-vps/openbao/<env>/`, **not encrypted** | without `seal.key`, the secrets and their copies cannot be read |
| Key of the copies of PostgreSQL | `postgresql.key` in `~/.local/share/goabonga-vps/backup/<env>/`, **not encrypted** | **no copy of the database can be read**, and nobody can make this key again |
| Access that reads the buckets | `storage.json`, next to it | nothing: the state of the bootstrap still has it |
| Credentials of OVHcloud and of the states | `infra/.env` | make them again with an administrator access |
| Key that signs the commits, and its passphrase | your keyring, and the GitHub secrets, which cannot be read back | a new key, that Flux and GitHub must trust |
| SSH key of the server | `~/.ssh/ovh_vps` | the rescue mode of OVHcloud |
| Authority and devices of the VPN | `/etc/openvpn/goabonga-vps`, on the server | create every device again |

Keep the copies out of both the server and the computer. One command makes one of all these files, encrypted, on a USB
stick, and another one checks it: see [Copy the local secrets](local-secrets.md). The passwords and the passphrases are
not in it.

```sh
export VPS_HOST=<server>
scripts/local-secrets.py export <directory of the stick> --vpn
```

## How the copies are made

| | PostgreSQL | OpenBao |
| --- | --- | --- |
| Copy | `pg_dump` of the databases `vps` and `auth`, one after the other | snapshot of the storage |
| Encrypted by | the pod, for the public key of the owner | OpenBao itself, with `seal.key` |
| Component | [postgresql-backup](../reference/components/postgresql-backup.md) | [openbao-backup](../reference/components/openbao-backup.md) |
| Starts | every 5 minutes | every 5 minutes |
| Kept | 3 days, and 35 days for the three made after 03:00 UTC | the same |

- **What can be lost:** what was written since the last copy started: a little more than 5 minutes, and
  10 when one copy fails. The target is 20 minutes. The alert `BackupTooOld` comes 12 minutes after the last
  success. It is an email only once a [mail server is given](alerts.md): until then, someone must look.
- **The server cannot destroy its copies.** Its accesses only add files. The buckets lock each version, so a
  file sent again under a known name does not remove the first one, which is the one that `scripts/backup.py`
  reads.
- **The server cannot read the copies of PostgreSQL**: the key that decrypts them is not there. For OpenBao it
  has the key, since OpenBao needs it to start.
- **A bad copy is a failure.** Before anything is sent, the dump is read up to its end, and its tables are
  counted. OpenBao checks its snapshot. The ci restores one each time that these files change, and each week.
- **A migration does not wait.** It gives up when a table is used for 5 seconds, so a copy stops as soon as
  something waits for it, and starts again 10 seconds later.

- **A migration gets a copy of its own**, made just before and kept for 35 days: see
  [The copy that comes first](migrations.md#the-copy-that-comes-first).

### What a copy of the database does not hold

- The roles, the settings and who may connect: they are in `kubernetes/components/postgresql/`, and the operator
  makes them again.
- Settings given to a database with `alter database`. There is none.
- The statistics: the script computes them again.

### When the database grows

A copy reads the two databases. `BackupSlow` warns when it takes more than a minute, `BackupLarge` when it is
bigger than 100 MiB. Then the next step is to archive the log of PostgreSQL, with the
[Barman Cloud plugin](https://cloudnative-pg.io/plugin-barman-cloud/), the only way that CloudNativePG supports
from its version 1.32. It was not chosen now:

- it only asks the storage to encrypt, or uses a key that it needs on the server: who takes the server could
  read every copy;
- its access must also list and read the buckets;
- it adds a controller, and a container next to the database, for a database that is nearly empty;
- to restore, it needs a second cluster of PostgreSQL, then a new name for the archive in Git.

### Why a pod each time

A pod every 5 minutes costs more than a process that stays, and holds nothing between two copies. Measured in the
ci on 24 December 2026, with a nearly empty database:

| For each copy | A pod each time | A process that stays |
| --- | --- | --- |
| Processor | 2.0 seconds | 0.6 seconds |
| Kubernetes events | about 10, kept for an hour | none |
| Memory between two copies | none | about 3 MiB |

For the two backups, that is about 1.4% of one processor out of the four, if the one of OpenBao costs as much: only
the one of PostgreSQL was measured. In exchange, Kubernetes itself
starts, stops and counts the copies, and the alerts read its answer. During a copy, `pg_dump` reached 11 MiB and
`rclone` 18 MiB, for a limit of 128 MiB each.

## How long a restoration takes

Measured in the ci on 24 December 2026, with a storage next to the cluster. The way to Gravelines and through your
own connection comes on top, and so does the time to notice and to decide: no alert is sent until a [mail server is given](alerts.md). The target
is 10 minutes.

| What is lost | Measured | The target |
| --- | --- | --- |
| Some data of PostgreSQL | 3 seconds for a small copy, 32 for one of 285 MiB, then 1 to change the names | can be met, if somebody is there |
| The volume of PostgreSQL | 20 seconds until the data is back | the same |
| The volume of OpenBao | 29 seconds until the data is back | the same |
| The server | not measured: see [Rebuild the server](#rebuild-the-server) | **not met**: its steps are done by hand |

The copy of 285 MiB took 37 seconds to make and send. Another one had to give way to a migration, and ended 44 seconds after it.

## Turn it on

Done in production on 26 December 2026, and to do again for a new environment, or after a lost key. In this order.
Nothing breaks when a step is late: without an access, only the copies fail.

1. Merge and deploy the two components. They are suspended: nothing is copied yet.
2. Create the buckets, which [costs money](ovhcloud.md#what-the-backups-cost): see
   [Create the storage of the backups](ovhcloud.md#create-the-storage-of-the-backups).
3. Make the key, and give the accesses to OpenBao, from the root of the repository. The credentials go from
   one command to the other, and are never shown:

    ```sh
    source infra/scripts/env.sh
    export KUBECTL="ssh -i $HOME/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    (cd infra/bootstrap && BOOTSTRAP_BACKEND=s3 terragrunt output -json backup) |
      scripts/backup.py init production
    ```

    It first checks that the accesses of the server can neither read nor remove a copy, and stops if they can. It
    also lets the role `backup` into the databases, which the operator only opens to their owners. When one of them is
    new, or empty again without a restoration, call `scripts/backup.py open production`: until then it has no copy, and
    the alert `BackupFailed` says it.

4. [Copy the new key](local-secrets.md) to a safe place.
5. After 5 minutes, the time for the accesses to arrive, try one copy of each and restore it in dry run:

    ```sh
    for name in postgresql openbao; do
      kubectl -n $name create job first --from=cronjob/$name-backup
      kubectl -n $name wait job/first --for=condition=Complete --timeout=240s
      scripts/backup.py restore production $name --dry-run
      kubectl -n $name delete job first
    done
    ```

6. Set `backup_suspended` to `"false"` in the two files `*-backup.yaml` of `kubernetes/environments/production/`,
   and deploy.

## Restore PostgreSQL

With `KUBECTL` as above. The script asks no question, and prints no data. It ends with 0 when all is done, 1 when
something failed and 2 when a parameter is wrong.

```sh
scripts/backup.py list production postgresql                  # the copies
scripts/backup.py restore production postgresql               # the last one, into vps_restored
scripts/backup.py restore production postgresql --before 2026-12-24T101500Z
```

**The live database is not touched.** Look at the other one first:

```sh
kubectl -n postgresql exec -it postgresql-1 -c postgres -- psql vps_restored
```

Then give it the name of the live one, whose clients are disconnected for a moment:

```sh
scripts/backup.py swap production
```

The old database stays under the name `vps_replaced_<time>`. Remove it once you do not need it:
`drop database`, in the same `psql`.

When the whole volume is lost, Flux makes a new, empty database by itself. Then
`scripts/backup.py restore production postgresql --replace` does both steps at once, and so does
`scripts/backup.py restore production accounts --replace`.

**The accounts** have their own database, `auth`, whose copies are made at the same time. The same commands bring it back,
without a change of the application:

```sh
scripts/backup.py restore production accounts                 # the last one, into auth_restored
scripts/backup.py swap production accounts
```

What the accounts encrypted needs the key that [OpenBao](#restore-openbao) holds: after the loss of the server, restore
both. A person whose account was removed after the copy is there again: remove it again.

After an intrusion, choose a copy from before it, with `--before`: a thief cannot remove a copy, but can send
false ones.

## Restore OpenBao

It replaces everything that OpenBao holds, so it must be asked for with `--replace`. OpenBao must run, with the
`seal.key` of the copy:

```sh
scripts/openbao.py init production                            # puts seal.key back, on a new server
scripts/backup.py restore production openbao --dry-run        # gets the copy, and checks it
scripts/backup.py restore production openbao --replace
```

Nothing here needs a secret that only OpenBao holds. The recovery key comes back with the copy: on a new server,
do not call `scripts/openbao.py init` between its first call and the restoration, or it refuses the
`recovery.key` that you have.

## Who may restore

The key of the copies is not on the server, so a restoration of PostgreSQL needs it from somewhere else. There are two
ways, and the first one is in place:

| | By hand | From a pipeline |
| --- | --- | --- |
| Where the key is | your computer, and its copy | a secret of a GitHub environment that asks for an approval |
| Without you | nobody can restore | the people of the list can |
| Risk | your computer is lost, or you are away | who controls the repository or GitHub can read every copy of the database |

The same goes for `seal.key` on a new server. The scripts are ready for both: they ask nothing, print no data, and
take the directory of the keys with `--directory`. The choice is yours, and nothing puts a key in GitHub today.

## What Git and the bucket give back

- The configuration of everything, from the repository.
- The states of Terraform. The bucket keeps their previous versions.
- The images and the charts, from their registries.

## What is lost with the server

- PostgreSQL and OpenBao: what is newer than the last copy.
  The settings of the [emails](alerts.md) are in OpenBao, and can be given again.
- The VPN: its authority and its devices, but for your own copy.
- Redis: the tasks that wait.
- Loki and Prometheus: the logs and the measures. What happened before the loss cannot be looked at.
- step-ca: the list of the certificates that it signed, and the accounts of its devices. It does not matter: the
  certificates last a day, and the devices make an account again.
- k3s: its objects. Flux makes them again, but for the Secrets of step-ca and OpenBao, that the scripts put back.
- The certificates of Let's Encrypt: made again, within its limits of requests.

## Rebuild the server

Not verified as a whole: no test does it from end to end. The parts are known, and the order follows from
what each one waits for.

1. Reinstall Ubuntu 26.04 from the control panel of OVHcloud, with the same SSH key.
2. Change `VPS_KNOWN_HOSTS` in the four GitHub environments: the host key is new. If the address
   changed, change `VPS_HOST` and the DNS records too.
3. Run `ansible-plan` by hand (`gh workflow run ansible-plan`), merge and approve its deployment. The
   server gets k3s, Cilium and Flux, which starts to apply the release of `kubernetes/production`.
4. `scripts/step-ca.py init production`: it makes a new intermediate from the **same** root. The key of
   step-issuer is new, so `step_ca_key_id` changes: put the printed value in
   `kubernetes/environments/production/step-issuer.yaml`, and deploy.
5. `scripts/openbao.py init production` puts the same `seal.key` back. Once OpenBao runs,
   [restore it](#restore-openbao). Without a copy, move the old `recovery.key` away instead, since it belongs to the
   lost one, call the script again for a new one, and write the secrets of the applications again.
6. [Restore PostgreSQL](#restore-postgresql), then the accounts, with `--replace`.
7. Create the devices of the VPN again.

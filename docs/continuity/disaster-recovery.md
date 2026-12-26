# PRA: disaster recovery plan

*Plan de reprise d'activité: how to start again after a loss.* For what keeps running during a problem, see the
[PCA](business-continuity.md).

**In the middle of a disaster? Go to [Decide](#decide). It takes one minute.**

## The targets, and what is possible today

The owner decided them on 24 December 2026:

- **RTO, the longest acceptable interruption: 10 minutes.**
- **RPO, the most data that may be lost: 20 minutes** of the last changes.

Neither is met today for a disaster. The times below are **estimated**: nobody ran these plans from end to end.
Each scenario has an identifier, which does not change: use it in a report.

| | Scenario | Back in | Target of 10 min | Data lost | Target of 20 min |
| --- | --- | --- | --- | --- | --- |
| `PRA-1` | [The server is lost](#1-the-server-is-lost), and reinstalled | 3 to 4 hours | **missed** | [what is newer than the last copy](#what-the-copies-change), and the rest of the disk | met for PostgreSQL and OpenBao |
| `PRA-1` | [The server is lost](#1-the-server-is-lost), and a new one is ordered | 4 to 8 hours, and the time of the delivery and of the DNS | **missed** | [what is newer than the last copy](#what-the-copies-change), and the rest of the disk | met for PostgreSQL and OpenBao |
| `PRA-2` | [The disk is lost](#2-the-disk-is-lost) | as above | **missed** | [what is newer than the last copy](#what-the-copies-change), and the rest of the disk | met for PostgreSQL and OpenBao |
| `PRA-3` | [The region is lost](#3-the-region-is-lost) | as a new server, elsewhere | **missed** | [what is newer than the last copy](#what-the-copies-change), and the rest of the disk | met for PostgreSQL and OpenBao |
| `PRA-4` | [The OVHcloud account is lost](#4-the-ovhcloud-account-is-lost) | days, or not possible | **missed** | everything on the disk, and the states | **missed** |
| `PRA-5` | [GitHub is lost](#5-github-is-lost) | the site does not stop. Deploying again: days | met for the visitors | none | met |
| `PRA-6` | [Data deleted by mistake](#6-data-deleted-by-mistake) | not measured | **not sure** | in PostgreSQL and OpenBao, what is newer than the last copy before the mistake. Elsewhere, what was deleted | met for PostgreSQL and OpenBao |
| `PRA-7` | [A compromise](#7-a-compromise) | one to two days | **missed** | everything since the way in, at least | **missed** |
| `PRA-8` | [The owner's computer is lost](#8-the-owners-computer-is-lost) | the site does not stop. A day to replace the keys | met for the visitors | none | met |

### What the copies change

[PostgreSQL and OpenBao are copied](../operations/backup.md) out of the server every 5 minutes, into Gravelines. By what
the ci measured:

- `PRA-1`, `PRA-2`, and `PRA-3` when only Strasbourg is lost: about 5 minutes of their data are lost, 10 when one copy
  failed. The VPN, the logs and the measures are lost.
- `PRA-4`: nothing. The buckets are in the same account.
- `PRA-6`: what was there at the last copy before the mistake comes back.
- `PRA-7`: a copy made before the way in was used, if it is less than 35 days old.
- The 10 minutes are still missed: a server is rebuilt by hand, and this was never measured.

The data lost is easy to accept today, since the database `vps` has no table. **It stops being so with the first
account**: their database has [no copy](../operations/accounts.md#what-is-lost-with-what) at all. What would close the gap is in [Reach the targets](#reach-the-targets).

## Decide

1. **Is it really lost?** An incident of the provider ends by itself, and the data are still there. Rebuilding loses
   them. Look at the state of the server in the control panel, and at what OVHcloud announces.
2. **Can OVHcloud say when it ends?**
    - In less time than a rebuilding, 4 hours: wait, and [warn the users](business-continuity.md#warn-the-users).
    - Longer, or no answer after an hour: start the plan on **another** server, and keep the first one until the end.
3. **Is somebody inside?** Then it is scenario [7](#7-a-compromise): the old keys must not be used again.
4. **Are the keys there?** Check the [table below](#what-must-exist-outside-of-the-server) before you delete anything.
   Without the root of the authority the plan still works, with new keys.
5. **Reinstalling erases the disk.** First, look at [what OVHcloud may keep](#what-ovhcloud-may-keep), or copy the disk
   from the [rescue mode](../runbooks/ssh-lost.md#rescue-mode) if it still reads.

Only the owner decides. Write the time of each decision in the [sheet](exercises.md#the-sheet).

## What everything depends on

```mermaid
flowchart LR
  owner["The owner's computer:<br>keys and credentials"] --> github["GitHub:<br>code, pipelines, secrets"]
  owner --> ovh["OVHcloud: server,<br>states in the bucket"]
  dns["DNS and domain name"] --> le["Let's Encrypt:<br>public certificate"]
  github --> ansible["Ansible: system,<br>k3s, Cilium, Flux"]
  ovh --> ansible
  ansible --> flux["Flux:<br>what runs in the cluster"]
  registries["ghcr.io and the<br>other registries"] --> flux
  owner -- "scripts/step-ca.py" --> authority["Internal authority"]
  authority --> flux
  le --> flux
```

| Provider | What it gives | Lost for a day | Lost for good |
| --- | --- | --- | --- |
| OVHcloud | the server (Strasbourg) and the bucket (Gravelines) | the site stops with the server | `PRA-4` |
| GitHub | the code, the pipelines, and `ghcr.io/goabonga`, the only place of the images and charts of the application | no deployment | `PRA-5` |
| The other registries | the images of the components | a new server cannot start | other sources to find, version by version |
| The DNS provider and the domain name | the public names. Nothing in the repository manages them | the site cannot be reached | another name |
| Let's Encrypt | the public certificate | nothing, for weeks | another authority that speaks ACME |

## What must exist outside of the server

No value is here: the repository is public. The [private sheet](private-sheet.md) says where each copy is.

| What | Its place today | A second place | Without it |
| --- | --- | --- | --- |
| The logins of OVHcloud, GitHub, the DNS and the domain, with their recovery codes | the password manager of the owner | the envelope | nothing of this plan is possible |
| The SSH key `ovh_vps` | the computer, the GitHub environments (which nobody can read back) | the encrypted copy | the rescue mode |
| The root of step-ca, and its password | the computer, and the password manager | the encrypted copy | a new authority |
| `seal.key` and `recovery.key` of OpenBao | the computer, not encrypted | the encrypted copy | what OpenBao held is lost |
| `postgresql.key`, which reads the copies of the database | the computer, not encrypted | the encrypted copy | **no copy of the database can be read** |
| `infra/.env` | the computer | the encrypted copy | new credentials, with the administrator login |
| The GPG key and its passphrase | the keyring, the GitHub secrets | the encrypted copy | a new key: [Rotate the GPG key](../runbooks/rotate-gpg-key.md) |
| The authority and the devices of the VPN | **the server only** | the encrypted copy, when made with `--vpn` | each device created again |
| The database, and what OpenBao holds | the server | two buckets in Gravelines, in the same OVHcloud account | lost |
| The code | GitHub | any clone, with all the history | |
| The images and charts of the application | `ghcr.io` | **none** but the disk of the server | built again from the code |

The third column is what should exist. *The encrypted copy* is the file that
[`scripts/local-secrets.py`](../operations/local-secrets.md) makes, on a USB
stick. Whether these copies were made is not known here. **It is the first thing to check**, before any rehearsal.

## What OVHcloud may keep

The [documentation of OVHcloud](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/using-automated-backups-on-a-vps)
says that a server has a *Standard* automated backup, one each week, which replaces the previous one. **Not
verified on this server**: look at the tab *Automated backup* of the control panel.

- If it is there, *Restore this VPS* brings the whole disk back, as it was up to 7 days before, keys included. It
  deletes the current data.
- After it, the certificates have ended: see [Internal certificates](../runbooks/internal-authority.md#steps), step 4.
- It is a copy of a running disk, and this page does not say where it is kept. It does not replace a backup of the
  database.
- **Never use it after a compromise.**

## 1. The server is lost

**What is lost**: the database, OpenBao, the tasks that wait, the logs, the measures, the devices of the VPN.

[Backup and recovery](../operations/backup.md#rebuild-the-server) has the technical steps. This is their order, with what
each one waits for and how long it may take:

| | Step | Waits for | Time |
| --- | --- | --- | --- |
| 1 | [Decide](#decide), and warn the users | | 10 min, estimated |
| 2 | Reinstall Ubuntu 26.04 with the SSH key, or [order a new server](#a-new-server) | the login of OVHcloud | 15 min, estimated. The delivery of a new one is not known |
| 3 | Write the new host key in `VPS_KNOWN_HOSTS`, in four environments | 2 | 10 min, estimated |
| 4 | [Put back the copy of the VPN](../operations/local-secrets.md#put-the-vpn-back) **before** Ansible, which only makes the keys that are missing. Not verified | 2 | 5 min, estimated |
| 5 | `gh workflow run ansible-plan`, merge, approve | 3 | 5 min for the plan and 9 for the apply on the server that already runs, measured. Longer on an empty one |
| 6 | `scripts/step-ca.py init production` | 5: the API of the cluster | 5 min, estimated |
| 7 | `scripts/openbao.py init production`. If there is no copy of OpenBao, move `recovery.key` away first | 5 | 5 min, estimated |
| 8 | Write the new `step_ca_key_id`, and deploy `kubernetes/` | 6 | about 30 min, measured for another change |
| 9 | Flux starts everything, and downloads every image | 8 | not measured on an empty server |
| 10 | [Restore OpenBao](../operations/backup.md#restore-openbao), then [the database](../operations/backup.md#restore-postgresql), with `--replace` | 9, the keys, and a copy | under a minute each in the ci, for small copies. Not measured from Gravelines |
| 11 | Without a copy of OpenBao: `scripts/openbao.py init production` again, and the secrets. In every case, the devices of the VPN | 9 | 20 min, estimated |
| 12 | [Check](#the-checks-at-the-end) | everything | 20 min, estimated |

The sum is over 2 hours when nothing goes wrong. The first time something will: hence 3 to 4 hours.

**Decision points.** After step 5, if `kubectl get nodes` is not `Ready`, stop and read
[the messages of Ansible](../operations/failures.md#ansible-failed-in-the-middle) rather than reinstall. After step 9,
open the site to the users only when the data are back.

### A new server

In addition, before step 3. The repository was never used with a second server: deduced from the code.

1. Order the same offer (4 vCPU, 8 GB, 75 GB, Ubuntu 26.04). It gets **another name and other addresses**.
2. Change the DNS records: `goabonga.com`, `www` and `api`, for IPv4 and IPv6. The old ones stay in the caches for the
   time that the records say.
3. Change `VPS_HOST` and `VPS_KNOWN_HOSTS` in the four environments.
4. Look at the name of the network interface with `ip route show default`. If it is not `ens3`, change `cilium_devices` in
   `kubernetes/environments/production/cilium.yaml`, and deploy it: the gateway answers on the interfaces of this list.
5. The devices of the VPN know the old address: each one needs its new profile, even if the keys were restored.
6. Last, and not urgent: `infra/configs/production/config.yaml` describes the old server. Remove it from the state,
   change the names, the addresses and the reverse DNS, then
   [import the new one](../operations/ovhcloud.md#import-an-existing-server). Until then, **do not merge a
   deployment of Terragrunt**.

## 2. The disk is lost

The server answers in rescue mode, but its disk does not read or is damaged.

1. Try to copy what still reads: the volume of PostgreSQL first, then `/etc/openvpn/goabonga-vps`. The directories are in
   [The disk fills up](../runbooks/alert-disk-almost-full.md#steps).
2. Look at [what OVHcloud may keep](#what-ovhcloud-may-keep).
3. Reinstall: scenario [1](#1-the-server-is-lost). The address stays, so there is no DNS to change.

## 3. The region is lost

The server is in Strasbourg, the states and the plans in Gravelines.

- **Strasbourg is lost**: order [a new server](#a-new-server) in another region.
- **Gravelines is lost**: the site goes on. Neither Ansible nor Terragrunt can be applied, since their plans are there.
  Kubernetes still deploys. If it lasts, create the bucket in another region: change `remote_state` in
  `infra/configs/production/config.yaml`, then
  [create the storage](../operations/ovhcloud.md#create-the-storage-of-the-states) and import the server again. The
  states can be made again: they describe one server, its reverse DNS, and the credentials. Never tried.
- **Both**: the same as scenario 4, with an account that works.

## 4. The OVHcloud account is lost

A login that is stolen, a payment that is refused, an account that is closed: the server and the bucket stop together.

1. Call the support, with the number of the account that the [private sheet](private-sheet.md) gives. An invoice that is
   not paid is the simplest cause to repair.
2. If the domain name or the DNS is in the same account, the names are blocked too. **To check, then to separate.**
3. At another provider, **not possible today without work**: the roles only need an Ubuntu 26.04 for amd64 with SSH, so
   Ansible and Flux should work (deduced). `infra/` only knows OVHcloud. Without the bucket the pipeline of Ansible
   applies nothing: run the playbook from the computer, with the commands at the end of
   [Flux did not finish](../operations/failures.md#flux-did-not-finish), without `flux_repair`.

## 5. GitHub is lost

What runs goes on, for as long as nothing must change: Flux keeps what it applied, and the images are on the disk. See the
[PCA](business-continuity.md#when-a-provider-does-not-answer). **Do not restart nor reinstall the server without a reason.**

1. Save what is left: `git fetch --all --tags` in each clone, and a copy of the images that run, before k3s removes an
   unused one. On the server, `sudo k3s ctr images ls` lists them and `sudo k3s ctr images export` writes them in a file.
2. Ask the support of GitHub.
3. To go on elsewhere, **days of work, never tried**: another place for the repository (`flux_repository` in
   `inventories/production/group_vars/all/flux.yml`, and `requirements.yml`), another registry for the images and
   charts of the application, and pipelines to write again, since they are GitHub Actions. Nothing can be read back from the
   secrets of GitHub: make each one again.

## 6. Data deleted by mistake

**First: stop what writes, and do not restart anything.**

1. Say exactly what was deleted, when, and by what.
2. **Rows or a table of PostgreSQL**: with a copy, [restore the last one from before the mistake](../operations/backup.md#restore-postgresql)
   next to the live database, with `--before`, and take what is missing.
3. **The object `Cluster` or its volume**: the data go away with it. With a copy, restore it with `--replace`. Without one,
   stop the server at once and copy the disk from the rescue mode. A recovery of files is a matter for a specialist,
   without any promise.
4. **A secret of OpenBao**: the engine `kv` keeps previous versions of a value, but the policy of the pod may not read
   them. Ask its provider for a new one: faster and safer.
5. **A state of Terraform**: the bucket keeps its previous versions. `aws s3api list-object-versions` shows them.
6. **A file of the repository**: undo the commit, see [Go back](../runbooks/go-back.md).

## 7. A compromise

Three runbooks, by what was touched: [the server](../runbooks/compromised-server.md),
[GitHub](../runbooks/compromised-github.md), [the computer](../runbooks/compromised-computer.md).

The rebuilding is the one of scenario 1, with two differences: **no old key is used again**, and the data come from a copy
made before the way in was used. Choose it with `--before`: a thief
cannot remove a copy, but can send false ones. `postgresql.key` is the exception to the first rule: only the old one reads
the old copies.

## 8. The owner's computer is lost

The site does not stop. [Your computer is lost or compromised](../runbooks/compromised-computer.md) has the steps.

- **With the encrypted copies**: [put them on a new computer](../operations/local-secrets.md#on-a-new-computer), then
  rotate every key.
- **Without them**: the root of the authority and `seal.key` are lost. The services go on until the intermediate ends, in
  December 2028. OpenBao goes on until its Secret is lost.

## The checks at the end

Everything must pass before the end is announced:

- The three addresses of [this runbook](../runbooks/site-or-api-down.md) answer 200, from another network.
- `kubectl -n flux-system get kustomizations,helmreleases`: every line is `True`.
- `kubectl get certificates --all-namespaces`: every line is `True`.
- The data: the date of the last row is the one that is expected.
- `ssh vpn@<server> list` answers, and a device connects.
- Grafana shows the measures of the last 10 minutes.
- `ansible-plan` and `terragrunt-plan` have nothing to deploy.
- The new keys are in the safe place, and the copies are made again.
- The [sheet](exercises.md#the-sheet) is written: the times, what was missing, what to correct here.

## Reach the targets

This is a **proposal**. Of all of it, only the [copies of PostgreSQL and OpenBao](../operations/backup.md) are in
service. The prices are the ones of the
[public catalogue of OVHcloud for France](https://eu.api.ovh.com/1.0/order/catalog/public/vps?ovhSubsidiary=FR), per month,
without tax and without commitment, read on 24 December 2026. The times are estimated.

Two things come first, whatever the choice. **A copy of the data** elsewhere, every 20 minutes at least:
it is in service, every 5 minutes. And **an alert
that wakes somebody**: 10 minutes include the time to know. With one person, who sleeps, no way that needs a human keeps
the target at night.

| Way | Back in | Data lost | Cost per month | Memory | Work |
| --- | --- | --- | --- | --- | --- |
| A. Copies of the data, and the rebuilding by hand of this page | 3 to 4 hours | the time between two copies | the storage: about 0.01 € per GB | none, or little | small |
| B. The *Premium* automated backup of OVHcloud: the whole disk each day, 7 days | not known, to measure | up to 24 hours, less with A | 1.84 € | none | very small |
| C. A, and an automated rebuilding: the keys ready outside of the server, one workflow, a prebuilt image of the disk or a mirror of the images | 45 to 90 minutes | as A | as A. A spare server is only paid when it is used | none | medium: about a week |
| **D. A warm standby**: a second server in Gravelines, with the same cluster, a copy of PostgreSQL that follows the first one, and an *Additional IP* that is moved | **about 10 minutes** when somebody is there to decide | seconds to minutes | 6.49 €, and the address, whose price is to be read | 8 GB more, on the second server | large: two to three weeks, then each change twice |
| E. Three servers, one cluster, replicated storage | minutes, without anybody | near none | 19.47 € at least | etcd and the copies of the data on each server of 8 GB: tight | very large: the network, the storage and the authority change |

- For D, OVHcloud says that an *Additional IP* moves between Gravelines, Roubaix and Strasbourg, and that the change itself
  can take [less than a minute](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/dedicated-servers/move-failover-ip).
  This page is about dedicated servers: to verify between two VPS. Without this address, a change of the DNS adds the
  time of its caches.
- A standby copies a mistake too: it never replaces a backup.
- Two servers do not decide safely by themselves which one is right. An automatic change needs a third place that watches.

**Recommended: A now, then C, then D if 10 minutes in a disaster is worth its price.** A gives the 20 minutes. C is
useful in every case, since D also needs a server that is built without a hand. D is the cheapest way to the 10 minutes, and
its real cost is the work, not the server.

**To decide by the owner**: pay for D, or keep 10 minutes for the daily incidents and accept 4 hours, then 90 minutes with
C, for the loss of the server.

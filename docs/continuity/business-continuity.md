# PCA: business continuity plan

*Plan de continuité d'activité: what goes on during a problem.* For starting again after a loss, see the
[PRA](disaster-recovery.md).

## What is accepted

Decided by the owner on 24 December 2026: **10 minutes of interruption, 20 minutes of lost data**. Compared with the
incidents that are not a disaster:

| Incident | Interruption | 10 minutes |
| --- | --- | --- |
| A pod restarts | seconds to a minute, estimated | met |
| k3s restarts | none for the visitors: the containers go on, deduced | met |
| The server restarts | 5 to 10 minutes, estimated, never measured | **not sure** |
| A new version of the api, the page or the worker does not start | none: Flux goes back by itself, deduced | met |
| A new version starts, but is wrong | about 30 minutes to [go back](../runbooks/go-back.md), measured on a correction | **missed** |
| PostgreSQL stops, and a restart is enough | 5 to 15 minutes once somebody knows, estimated | **not sure** |
| Any of them, when nobody looks | until somebody looks: **no alert is sent** until a [mail server is given](../operations/alerts.md), nor when the server is down | **missed** |

Data are only lost with the disk or by a mistake. The copies are [off in production](../operations/backup.md#turn-it-on), so
everything is lost then, and the 20 minutes are **missed**. With them on, about 5 minutes would be lost, 10 when one copy
failed. See the [PRA](disaster-recovery.md#the-targets-and-what-is-possible-today).

## What must go on, what can wait

A proposal, from what the visitors see:

| Priority | Service | Can wait |
| --- | --- | --- |
| 1 | the page, `goabonga.com`, with the gateway, the public certificate and the DNS | 10 minutes |
| 1 | the api, with PostgreSQL | 10 minutes |
| 2 | step-ca and cert-manager | 8 hours: then the first internal certificates end |
| 3 | the worker and Redis: nothing sends a task today | a day |
| 3 | SSH, the VPN, the pipelines | a day, if nothing else is broken |
| 4 | Flux | days: nothing new is deployed |
| 4 | Prometheus, Loki, Alloy, Grafana | days, but nobody sees the next problem |
| 4 | OpenBao and External Secrets: no application uses them today | until the first secret |

## Where one failure stops everything

| Only one | What stops | What limits it today |
| --- | --- | --- |
| The server, its disk, its region | everything | nothing |
| The node of k3s, Cilium, the gateway | everything | the containers go on while k3s restarts |
| PostgreSQL | the api | the data stay when the pod goes |
| The network and the account of OVHcloud | everything, the states too | nothing |
| The DNS and the domain name | the public names | the caches, for a time |
| step-ca | the renewals, then everything | at least 8 hours of valid certificates |
| GitHub | the deployments | what runs does not need it |
| **The owner** | every decision, every repair | nothing |

## What already limits an interruption

- A change is reviewed, and applied [as it was read](../operations/deploy.md#what-is-applied-is-what-you-read).
- A change of SSH or of the firewall that locks everybody out undoes itself after 2 minutes (tested).
- A failed upgrade of Cilium, of the api, the page or the worker goes back by itself.
- The migrations run in a transaction, before the api, which stays as it was when they fail (tested).
- The programs read their new certificates without a restart (tested for most of them).
- The logs written while Loki restarts are not lost (tested).
- cert-manager renews the public certificate long before its end, so a problem of Let's Encrypt leaves time.

## Degraded modes

| Without | What the visitors have | How long it can last |
| --- | --- | --- |
| the api or PostgreSQL | the page opens: its server never calls the api. The version of the api is missing | until it is repaired |
| the page | the api answers the programs that call it | until it is repaired |
| the VPN | everything. The administration goes through SSH | with no limit |
| SSH from the Internet | everything. The administration goes through the VPN, to the same SSH, or the rescue mode | until something breaks |
| the monitoring | everything | days, with [checks by hand](../runbooks/regular-checks.md) |
| step-ca | everything | 8 hours without a risk, 24 at most |

### When a provider does not answer

| Provider | What still works | What does not |
| --- | --- | --- |
| **GitHub** | the site, and every pod, even after a restart. Flux keeps the files that it has read; if its own pod restarts it waits, and changes nothing | deploying, releasing, approving, going back |
| **ghcr.io, or another registry** | **a pod restarts**: every image is named by its version, and an image that is on the disk is not downloaded again. A restart of the server too, since the disk stays | a new version, a new server, and an image that was removed because nothing used it |
| **The bucket of OVHcloud** | the site, and the deployments of Kubernetes | Ansible and Terragrunt |
| **Let's Encrypt** | the site, for weeks | a new public name |

All of this is **deduced** from the code and never tested. A test costs little in the development VM: see
[Exercises](exercises.md#what-to-rehearse).

Without GitHub, a repair by hand on the server is possible, but Flux puts back what its files say. Stop it first, and start
it again with `false`, once `main` holds the same repair:

```sh
kubectl -n flux-system patch kustomization cluster --type=merge -p '{"spec":{"suspend":true}}'
kubectl -n flux-system patch kustomization vps-api --type=merge -p '{"spec":{"suspend":true}}'
kubectl -n flux-system patch helmrelease vps-api --type=merge -p '{"spec":{"suspend":true}}'
```

This example is for the api. Not verified.

## Planned maintenance

1. Choose a time with few visitors, and with the owner available for two hours after. Never before a holiday.
2. Announce it, with its beginning and its longest duration.
3. Look at [the state before](../runbooks/regular-checks.md#each-week): never start on something that is already broken.
4. One change at a time, with its way back read before.
5. Check, then announce the end. Write the real interruption in the [sheet](exercises.md#the-sheet).

## Warn the users

**No channel exists today**: no status page, no list of addresses. The page runs on the server that may be down, so
the announcement must live elsewhere. To decide by the owner: where, and tell the users before they need it.

Two sentences are enough. Say what does not work and since when, and when you will write again. No cause that is not
certain, no address, no detail that helps an attacker:

> Since 14:10, the site does not answer. We are working on it, and will write again here before 15:00.

## One person only

Today the owner alone may act, approve and pay. There is no other person of trust: **if the owner is not available, nothing
is repaired**, and everything goes on until it breaks or until an invoice is not paid.

- The dates that stop everything by themselves are in
  [Regular checks](../runbooks/regular-checks.md#the-dates-that-nothing-announces).
- Before a long absence: the weekly checks, no change in the last two days, and the payments up to date.
- **A sealed envelope** lets somebody close or keep the service even without technical knowledge. Its content is in the
  [private sheet](private-sheet.md#the-envelope). Who receives it is a decision of the owner.

The owner can name persons who may start [some runbooks from GitHub](../operations/run-a-runbook.md). Nobody is named
today, and it does not replace the envelope: a pipeline needs GitHub, a server that answers, and an approval.

## What would improve it

Nothing of this is in service. The efforts and the costs, per month, are estimated.

| Improvement | What it changes | Cost | Effort |
| --- | --- | --- | --- |
| Watch from outside, and [give a mail server](../operations/alerts.md) to the alerts | the interruption is known: **nothing else matters as much** | none to a few euros, by the service | a day |
| [Turn on the copies of the data](../operations/backup.md#turn-it-on), which are written and tested | the 20 minutes | see [what they cost](../operations/ovhcloud.md#what-the-backups-cost) | an hour or two |
| Copies of the keys, the envelope | the plans become possible | none | half a day |
| Rehearse the PRA in the VM | real times instead of estimated ones | none | a day, then a day a year |
| A page of status elsewhere | the users know | none to a few euros | half a day |
| A faster way to go back: move the branch to an earlier release after an approval, without the whole chain | a wrong version for less than 10 minutes, perhaps: the last applies took 1 to 3 minutes | none | some days |
| Keep the images of the application in a second registry | the independence from ghcr.io | the storage | a day or two |
| [A warm standby](disaster-recovery.md#reach-the-targets) | 10 minutes in a disaster too, when somebody is there | 6.49 € and the address | two to three weeks |

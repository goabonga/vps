# A migration failed

**First: nothing is broken for the visitors. The database and the api stay as they were. Read why:**

```sh
kubectl -n vps logs job/vps-bdd
```

| | |
| --- | --- |
| Identifier | `RB-failed-migration` |
| Use it when | the job `vps-bdd` failed, or `vps-api` waits for `vps-bdd` |
| Who, access | the owner, with SSH on the server to read, and a commit to repair |
| Pipeline | by hand: the repair is a commit |
| Impact | none for the visitors. No new version of the api can be deployed |
| Duration | [about 30 minutes](go-back.md) for the deployment of the repair |
| Last verified | a failure, then its repair by a commit: `tests/vps-bdd`. Never in production |

## Check first

[Connect](index.md#connect), then make sure that the database itself answers:

```sh
kubectl -n postgresql get pods
kubectl -n flux-system get kustomization vps-bdd vps-api
```

If it does not: [PostgreSQL is down](postgresql-down.md), then step 2.

## Steps

Flux does not try again before a commit changes `kubernetes/components/vps-bdd/`.

1. **The migration is wrong.** Correct it in `application/bdd/`, then
   [deploy the release](../operations/deploy.md#deploy-a-new-version-of-the-application) that holds the correction.
   It changed nothing in this database, so it can be rewritten, unless another environment has run it.
2. **Something else failed**, such as PostgreSQL. Once it works again, commit a change of a value, such as
   `backoffLimit`, in `kubernetes/components/vps-bdd/release.yaml`, and deploy.

## It worked when

`kubectl -n vps get job vps-bdd` shows `Complete`, and both lines of `kubectl -n flux-system get kustomization
vps-bdd vps-api` are `True`.

## Go back

**Do not deploy a previous release of `vps-bdd`** once a newer one has changed the tables: its job fails. See
[Only go forward](../operations/migrations.md#only-go-forward).

## If it fails

The migration passed but the data is wrong: write another migration that repairs it. What the first one removed is
only in a copy made before it: [restore it next to the live database](../operations/backup.md#restore-postgresql), and take
what is missing. While the copies are [off](../operations/backup.md#turn-it-on), it is lost.

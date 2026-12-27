# Change the database

The tables of the application are described in `application/bdd/`: its models, and the migrations that bring a
database from one state to the next. Nobody changes a table by hand.

## Add a table

1. Write its model and its migration, and try them on your computer: see
   [The database](https://github.com/goabonga/vps/blob/main/application/README.md#the-database) in
   `application/README.md`. Read what Alembic wrote before you keep it.
2. Merge it. The release publishes `vps-bdd`, then the api and the worker, which embed the models.
3. In one commit, name the new charts, tag and digest, in `kubernetes/components/vps-bdd/source.yaml` and in the
   one of each service that needs the table. Then [deploy](deploy.md) as usual.

**A migration only adds what the running services can ignore.** The previous api still runs while the tables
change. So removing or renaming a column takes two releases: the first one stops using it, the second one removes
it. The ci checks it, see below.

## What the ci refuses

`application/migration_checks.py` runs each migration on a real PostgreSQL, with rows in its tables, up, down and
up again. It compares the catalog of the database before and after, so it also sees what a migration hides in a
function or in Python. A new table, or a new column that may be empty or has a default, passes. What follows fails
until the migration says why it is safe, in `breaks`:

| It finds | What could happen to the release that still runs |
| --- | --- |
| `remove` a table, a column, an index... A new name is a removal too | it uses something that is gone |
| `change` a type, a default, a view... | it reads or writes something else |
| `add` a required column, a constraint or an index to a table in use | what it writes is refused, or waits |
| `write the rows of` a table: an `UPDATE`, or a table that PostgreSQL writes again | it waits until the end of the migration |

```python
breaks = {"remove column link.title": "the api stopped reading it in 0.4.0"}
loses = ["column link.note"]
```

- `loses` names the tables and the columns that `downgrade()` removes with their data. A list that is not exact
  fails. The first migration needs none: its `downgrade()` leaves no table.
- A migration that cannot be undone says why in `irreversible`, and its `downgrade()` raises.
- A migration that makes a table comes with rows, in `application/bdd/tests/functional/rows/<revision>.sql`: a table
  that stays empty fails.
- The migrations of the accounts, in `application/auth/`, pass the same checks, with their rows in
  `application/auth/tests/functional/rows/`.

**What it does not see**: a lock that a migration takes by hand, how long a migration takes on the real tables, and a
reason that is wrong. It does not run the previous api either: the api uses no table today, so that test would prove
nothing. Add it with the first table.

## What happens in the cluster

```mermaid
flowchart LR
  chart["new chart<br>of vps-bdd"] --> job["job: the migrations,<br>in one transaction"]
  job -- "done" --> api["the api is updated"]
  job -- "failed three times" --> same["the database and the api<br>stay as they were"]
```

The job runs once for each release, with the certificate `bdd.vps.svc`. A migration waits 5 seconds at most for a
table that is in use, then gives up, so that the services do not wait behind it.

## The copy that comes first

A deployment that changes `vps-bdd` or `vps-auth` copies both databases before Flux sees the new release, and a copy
that fails for one of them is no copy. `kubernetes-apply` starts the job of the [backup](backup.md), and waits until the
copy is in the storage. **Without a copy, nothing is deployed**: the branch that Flux follows does not move. Correct the
cause, see [A copy failed](../runbooks/alert-backup-failed.md), then run the failed job again. A deployment that changes
neither of them does not wait for a copy.

- The name of the copy is in the summary of the run. It is kept for 35 days, and `scripts/backup.py` restores it with
  `--name`.
- What is written between this copy and the migration, a few minutes, is not in it. It is in the next copies, one every
  5 minutes, which are kept for 3 days.
- Where `backup_suspended` is `"true"`, there are no copies: the migration runs without one, and the run shows a
  warning. It is also the only way to deploy a migration while the storage is down.
- Development has no pipeline, so no copy either. The same goes for a new server that Flux fills by itself.

## When a migration fails

The api that runs is not touched. But Flux changes nothing of the api either, until the migrations work. The
deployment is not recorded: see [Flux did not finish](failures.md#flux-did-not-finish).

[A migration failed](../runbooks/failed-migration.md) has the steps. A failure, then its repair by a commit, are tested in
a real cluster (`tests/vps-bdd/`). Not verified in production.

**The accounts have no job.** Each pod of `vps-auth` runs the migrations before it starts, and the old pod is already gone.
So when an upgrade fails, Flux puts the previous image back, whose tables may be older than the ones that it finds. That
image leaves them as they are, and starts. The accounts do not answer in between.

## The ways back

| What is wrong | The way back | What is lost |
| --- | --- | --- |
| The migration fails | nothing to do: it is one transaction, see above | nothing |
| The new api is wrong, the tables are not | [go back](../runbooks/go-back.md) with the api only: it works with the new tables | nothing |
| The new tables are wrong | the services first, then [the tables](../runbooks/go-back.md#the-tables), with `downgrade()` | what was written in what the migration added: its `loses` |
| The migration removed or changed data that is needed | [restore the copy next to the live database](backup.md#restore-postgresql), by hand, and take what is missing | what changed since the copy, for what you take from it |
| The whole database is wrong | [restore a copy](backup.md#restore-postgresql) in its place, by hand | everything written since the copy |

**The tables go back with the last image**, never with a previous release of `vps-bdd`: its image does not know the newer
migrations, and its job fails. So `goBack`, in the values of the chart, names the revision to stay at. Flux cannot
migrate forward again, since Git says so. The next version of the chart ignores this value, and goes forward. When Flux
goes back by itself after a failure, it runs no migration.

The accounts have no job, so no such value. Their service first goes back to the earlier image, then its pod runs the last
image once before it starts, to undo the migrations: see [The tables](../runbooks/go-back.md#the-tables).

What nobody can promise:

- A column that comes back with `downgrade()` is empty. Only a copy has its data.
- `downgrade()` is tested with the rows of the tests, not with the ones of production.
- That the previous api works with the new tables is a rule that the ci checks on the tables, not on the api.
- **A way back within 10 minutes, which is the objective.** The services alone take about 30 minutes. The services, then
  the tables, take two deployments: about an hour, estimated. When it is urgent, go back with the services first, without
  touching the database.

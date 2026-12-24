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
it.

## What happens in the cluster

```mermaid
flowchart LR
  chart["new chart<br>of vps-bdd"] --> job["job: the migrations,<br>in one transaction"]
  job -- "done" --> api["the api is updated"]
  job -- "failed three times" --> same["the database and the api<br>stay as they were"]
```

The job runs once for each release, with the certificate `bdd.vps.svc`. A migration waits 5 seconds at most for a
table that is in use, then gives up, so that the services do not wait behind it.

## When a migration fails

The api that runs is not touched. But Flux changes nothing of the api either, until the migrations work. The
deployment is not recorded: see [Flux did not finish](failures.md#flux-did-not-finish).

1. Read why. The job stays, with its logs:

    ```sh
    kubectl -n vps logs job/vps-bdd
    ```

2. Repair. Flux does not try again before a commit changes `kubernetes/components/vps-bdd/`:
    - **the migration is wrong**: correct it in `application/bdd/`, then deploy the release that holds the
      correction. It changed nothing in this database, so it can be rewritten, unless another environment
      has run it;
    - **something else failed**, such as PostgreSQL: once it works again, commit a change of a value, such as
      `backoffLimit`, in `kubernetes/components/vps-bdd/release.yaml`.

A failure, then its repair by such a commit, are tested in a real cluster (`tests/vps-bdd/`). Not verified in
production.

## Only go forward

Once a newer release has changed the tables, do not deploy a previous release of `vps-bdd`: its image does not
know the newer migrations, and its job fails. When Flux goes back by itself after a failure, it runs no migration.

To undo a change, write a new migration that undoes it. It does not bring back the data that the first one
removed: **PostgreSQL has [no backup](backup.md)**. `downgrade` is for development only.

# A copy is large

**First: nothing is broken. A copy is over 100 MiB, and about 1500 of them are kept: look at what grows, then at the cost.**

| | |
| --- | --- |
| Identifier | `RB-alert-backup-large` |
| Use it when | the alert `BackupLarge` is on: a copy of PostgreSQL or of OpenBao is over 100 MiB for 15 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: what to do with the data is a decision |
| Impact | none for the visitors. The storage costs more, and the copies become slower |
| Duration | 10 minutes to read, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then read the size of the last copy. `<name>` is `postgresql` or `openbao`:

```sh
kubectl -n <name> get jobs
kubectl -n <name> logs job/<the last job> --all-containers | grep 'copied bytes='
```

## Steps

1. For PostgreSQL, see which tables take the space:

    ```sh
    kubectl -n postgresql exec postgresql-1 -c postgres -- psql vps -c \
      "select relname, pg_size_pretty(pg_total_relation_size(oid)) from pg_class where relkind = 'r' order by pg_total_relation_size(oid) desc limit 10"
    ```

2. It grew at once: a program writes without end, or keeps what it should remove. Correct the program first.
3. It grows with the use: this is normal. [Backup and recovery](../operations/backup.md) says what comes next. Read the
   [public prices](https://www.ovhcloud.com/en-ie/public-cloud/prices/) for what is kept: 1500 times the size, about.

**Do not try to remove copies to save space.** The storage locks them, on purpose.

## It worked when

The next copies are under 100 MiB, or the next way to copy is decided and planned.

## Go back

Nothing to undo.

## If it fails

The copies go on, whatever their size, until one takes more than 4 minutes: [A copy is slow](alert-backup-slow.md).

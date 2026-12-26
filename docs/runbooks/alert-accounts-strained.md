# The accounts limit who calls them

**First: is somebody attacking, or is an application wrong? The sign in the alert says where to look.**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-strained` |
| Use it when | the alert `AccountsStrained` is on for 5 minutes: one of the signs `account-guessed`, `many-emails`, `many-device-codes`, `client-errors`, `crowd` or `slow-database`, or no place is left for who signed in before |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | some people wait, or are refused with a status 429 or 503 |
| Duration | 10 to 30 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth logs deployment/auth -c auth --since=1h | grep attack-
kubectl -n auth top pods --containers
```

## Steps

1. Do what [the table of the signs](../operations/accounts-attacks.md#what-to-look-at) says for this one.
2. `client-errors` right after a change of a secret: the application still has the old one. Give it the new one.
3. `slow-database`, or no place left without another sign: PostgreSQL is slow. Look at its memory, its disk, and
   [the last copy](alert-backup-slow.md).

## It worked when

the alert goes away. The limits loosen by themselves once the sign is over.

## Go back

Nothing to undo.

## If it fails

The accounts have 8 connections to PostgreSQL at most. Do not raise this alone: the total is counted in [postgresql](../reference/components/postgresql.md).

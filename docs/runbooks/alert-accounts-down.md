# The accounts do not answer

**First: is it only them? When the api does not answer either, start with [PostgreSQL](postgresql-down.md).**

| | |
| --- | --- |
| Identifier | `RB-alert-accounts-down` |
| Use it when | the alert `AccountsDown` is on: nothing measures a pod of the accounts for 5 minutes |
| Who, access | the owner, with SSH on the server |
| Pipeline | by hand: it depends on what the log says |
| Impact | nobody can sign in with them. The site and the api do not use them. An update takes less than a minute, and does not start the alert |
| Duration | 5 to 20 minutes, estimated |
| Last verified | that the alert starts: `tests/prometheus`. The rest is deduced from the code |

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n auth get pods,externalsecrets,certificates
kubectl -n auth describe pods | tail -20
kubectl -n auth logs deployment/auth -c auth --tail=50
```

## Steps

1. Find the cause:

    | What you see | What to do |
    | --- | --- |
    | `auth-keys` is not ready, or the pod waits for this Secret | OpenBao is closed, or the key was never made: [OpenBao](openbao.md), then step 2 |
    | `auth-clients` is not ready, or the pod waits for this Secret | the secret of an application is missing: [make it](../operations/accounts.md#replace-the-secret-of-grafana) |
    | `auth-tls` is not ready | [Internal certificates](internal-authority.md) |
    | the container `migrations` failed | read its log: `kubectl -n auth logs deployment/auth -c migrations`. The previous version is not running meanwhile: [go back](go-back.md) to it |
    | the log speaks of PostgreSQL | [PostgreSQL is down](postgresql-down.md) |
    | `OOMKilled` | [A pod restarts](pod-restarts.md) |
    | the pod is ready | the measures are what is missing: [Nothing measures the server](alert-measures-missing.md) |

2. Only for a first installation, make the key from your computer. The script never replaces one that exists:

    ```sh
    scripts/openbao.py make auth/auth encryption-keys
    ```

## It worked when

`kubectl -n auth get pods` shows the pod ready, with no restart since. The alert goes away in a minute or two.

## Go back

Nothing to undo. **Never write another key over `encryption-keys`**: what the first one encrypted would be lost.

## If it fails

What needs the accounts must keep another way in. The database `auth` holds everything: do not remove it.

# The accounts

How to start [the accounts](../architecture/accounts.md), let the first person in, and manage them. They answer
on the Internet, and **no outside pentest was done**. Their console only answers in the VPN.

## Start them the first time

The order matters: the deployment waits for the key and for the secret of Grafana, and fails after 15 minutes without
them.

1. **The VPN**: your computer is [a device](vpn.md#give-access-to-someone), and
   [trusts the root](vpn.md#trust-the-pages-of-the-vpn). It finds the names of the accounts as
   [every page of the VPN](vpn.md#open-a-page-of-the-vpn).

2. **The public record** of `auth_name`: it leads to the server, as the ones of the site. Let's Encrypt calls it on the
   port 80 to give the certificate. The console needs no record.

3. **The key** that encrypts what the accounts keep. OpenBao must run. Nobody sees the key, and it is made once:

    ```sh
    export KUBECTL="ssh ubuntu@<server> sudo k3s kubectl"
    scripts/openbao.py make auth/auth encryption-keys
    ```

    Then **the secret of Grafana**, for both sides:

    ```sh
    scripts/openbao.py share auth/auth monitoring/grafana grafana-client
    ```

4. **The deployment**: [merge and approve](deploy.md#merge-and-approve) it.

5. **The first administrator**. The command prints a link, to open once from the VPN:

    ```sh
    ssh ubuntu@<server> sudo k3s kubectl -n auth exec deployment/auth -c auth -- \
      /usr/bin/python3 -m vps_auth.admin invite <email> --administrator
    ```

    The link gives an administrator: send it to nobody. Choose a password, then add a passkey or an authenticator:
    without a second factor, the console stays closed.

6. **Grafana**: give yourself its role `admin`, see [below](#let-somebody-in-grafana). If Grafana started before its
   secret was there, start it again:

    ```sh
    ssh ubuntu@<server> sudo k3s kubectl -n monitoring rollout restart deployment/grafana
    ```

7. **The emails**, now or later: see below. Until then, a link comes from a command only.

8. **The copies**, before the first real account. They are on in production, but the operator only opens a new database
   to its owner. Open it to them, as soon as it exists:

    ```sh
    scripts/backup.py open production
    ```

    Until then, the copies of the application and of OpenBao go on, but each job of PostgreSQL fails: the alerts
    `BackupFailed` and `BackupTooOld` come, and no [migration](migrations.md#the-copy-that-comes-first) is deployed. In
    another environment, [turn the copies on](backup.md#turn-it-on): it opens the databases too.

Step 3 can be done before the accounts exist. When it was forgotten, do it, and they start by themselves: run the failed
job again.

## Turn the emails on

The accounts have settings of their own, which can have the same values as
[the ones of the alerts](alerts.md#turn-the-emails-on). They are asked for, never shown, and kept in OpenBao only:

```sh
export KUBECTL="ssh ubuntu@<server> sudo k3s kubectl"
scripts/accounts-email.py set
```

The accounts restart, for less than a minute. Then ask for a new password on the page of the sign-in: the email
arrives, or the alert `AccountsEmailFailing` starts within 5 minutes.

## Who may do what

A first installation has one account, and **no group and no role**. The applications and their roles come from Git, or
from the console. The groups are data: an administrator makes them in the console, or with a command. A person gets the
roles of their groups.

## Let somebody in Grafana

Its roles are `admin`, `editor` and `viewer`. In the console, make a group, give it a role in Grafana, and add people. Or
with the commands, for the first administrator:

```sh
admin="ssh ubuntu@<server> sudo k3s kubectl -n auth exec deployment/auth -c auth -- /usr/bin/python3 -m vps_auth.admin"
$admin group create administrators
$admin group give administrators grafana admin
$admin group add administrators <email>
```

The name of a group is free: only its roles count. To take the role back, remove the person from the group.

## Replace the secret of Grafana

When it leaked, or once a year. Both sides read it when they start, so nobody enters Grafana with the accounts meanwhile:

```sh
scripts/openbao.py share auth/auth monitoring/grafana grafana-client
```

Wait 5 minutes, for External Secrets to copy it, then restart both:

```sh
kubectl -n auth rollout restart deployment/auth
kubectl -n monitoring rollout restart deployment/grafana
```

## Turn the sign-in of the page on

It is on in both environments. Whoever has an account signs in from the Internet. The console stays in the VPN.

`sign_up` says whether anybody can open an account, in `vps-auth.yaml` and in `vps-ssr.yaml`: both hold the same value.
It is `true` in production and needs [the emails](#turn-the-emails-on). A new account has no role. With `false`, an account
comes by an invitation, and the links of a sign-up that are on their way stop working.

**The secrets come before the files.** With these files, the accounts do not start until the ssr and the api have their
secrets: Flux waits 5 minutes, then goes back to the previous release, and does not try again by itself.

1. OpenBao must run. Make the secrets of both clients, and the key of the sessions. Nobody sees them, and nothing uses them
   yet:

    ```sh
    export KUBECTL="ssh ubuntu@<server> sudo k3s kubectl"
    scripts/openbao.py share auth/auth vps/api api-client
    scripts/openbao.py share auth/auth vps/ssr ssr-client
    scripts/openbao.py make vps/ssr session-keys
    ```

2. In `kubernetes/environments/<env>/`, give `vps-auth.yaml`, `vps-api.yaml` and `vps-ssr.yaml` the paths under
   `kubernetes/components/sign-in/`, their settings, their dependencies and their health checks, as in the environments that
   have it. `accounts_ca` is the authority of the certificate of the accounts: a public one in production.

3. Deploy it. The accounts stop for less than a minute. The page answers at once, and people sign in once External Secrets
   copied the secrets: 5 minutes at most, and a minute or two for the pods to see them.

4. To let somebody call `/api/admin`, give the role `admin` of the application `vps-api` to a group.

In **the development VM**, `scripts/dev-vm.sh deploy` does the step 1 in this order. A VM that follows `main` by itself does
not: run the step 1 there before the merge of a change that turns the sign-in on, with the `KUBECTL` of
[the development page](../start/development.md#the-cluster-of-the-vm).

When the files came first and Flux went back, make the secrets, wait until `kubectl -n auth get externalsecret auth-clients`
says `True`, then ask for another try:

```sh
now=$(date +%s)
kubectl -n flux-system annotate --overwrite helmrelease/vps-auth \
  reconcile.fluxcd.io/requestedAt="$now" reconcile.fluxcd.io/forceAt="$now"
```

To turn it off, put the paths back: the sessions end by themselves within 12 hours.

To replace a secret of a client, run its `share` again, wait 5 minutes for External Secrets to copy it, then restart
`deployment/auth`: the api and the ssr read theirs at each use. To replace the key of the sessions, write a new one with
`scripts/openbao.py put vps/ssr session-keys`: everybody signs in again.

## The commands

What the console does not do, or when nobody can enter it. After the name of the command, `--help` says what it needs:

```sh
kubectl -n auth exec deployment/auth -c auth -- /usr/bin/python3 -m vps_auth.admin --help
```

They are written in the log of the accounts, and told to every administrator.

## An update is a short outage

PostgreSQL has few connections, so the old pod stops before the new one starts. During less than a minute, nobody signs
in, and the applications cannot check a token. Who is signed in stays signed in.

## What is lost with what

| Lost | What goes away |
| --- | --- |
| OpenBao, or `encryption-keys` | the keys that sign the tokens, and the authenticators. The accounts and their passwords stay |
| The database `auth` | everything, but for [the last copy](backup.md#restore-postgresql). The people who came or changed something after it do it again |

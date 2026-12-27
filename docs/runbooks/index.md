# Runbooks

Something is wrong, or a task is due. Find the line, open the page, follow it.

## Connect

Most commands run on the server. Open a shell on it, once:

```sh
ssh -i ~/.ssh/ovh_vps ubuntu@<server>
alias kubectl='sudo k3s kubectl'
```

No answer? Go to [The site or the api does not answer](site-or-api-down.md) when nothing answers at all,
or to [SSH access is lost](ssh-lost.md) when only SSH does not.

The scripts of the repository run on your computer, from its root. They reach the cluster through SSH:

```sh
export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
```

`<server>` and the contacts are in your [private sheet](../continuity/private-sheet.md).

## What do you see?

| Symptom | Runbook |
| --- | --- |
| The site or the api does not answer, or answers with an error | [The site or the api does not answer](site-or-api-down.md) |
| A browser says that the certificate is not valid | [Public certificate](public-certificate.md) |
| A pod restarts, `CrashLoopBackOff`, `OOMKilled` | [A pod restarts](pod-restarts.md) |
| `api/ready` answers 503, PostgreSQL does not start | [PostgreSQL is down](postgresql-down.md) |
| `openbao-0` is not ready, OpenBao is sealed | [OpenBao is sealed or lost](openbao.md) |
| Many services refuse each other at once, `x509` in the logs | [Internal certificates](internal-authority.md) |
| A deployment does not appear, waits, or failed | [A deployment is blocked](deployment-blocked.md) |
| The last deployment broke something | [Go back to an earlier version](go-back.md) |
| The job `vps-bdd` failed | [A migration failed](failed-migration.md) |
| SSH refuses you or does not answer | [SSH access is lost](ssh-lost.md) |
| A device of the VPN is lost, or the VPN does not answer | [VPN](vpn.md) |
| A login, a change or a process that nobody knows | [The server](compromised-server.md), [GitHub](compromised-github.md) or [your computer](compromised-computer.md) is compromised |
| The server is lost, or OVHcloud or GitHub is closed to you | [PRA, the disaster recovery plan](../continuity/disaster-recovery.md) |

## Which alert is it?

They are [sent by email](../operations/alerts.md) once a mail server is given. Until then, and for the last three, only a
[look at them](../operations/daily.md#look-at-the-alerts) says it.

| Alert | Severity | Runbook |
| --- | --- | --- |
| `MeasuresMissing` | critical | [Nothing measures the server](alert-measures-missing.md) |
| `DiskAlmostFull` | critical | [The disk fills up](alert-disk-almost-full.md) |
| `MemoryAlmostFull` | warning | [The memory is almost full](alert-memory-almost-full.md) |
| `CertificateNotRenewed` | critical | [A certificate is not renewed](alert-certificate-not-renewed.md) |
| `FluxNotReady` | warning | [Flux is not ready](alert-flux-not-ready.md) |
| `BackupTooOld` | critical | [The last copy is too old](alert-backup-too-old.md) |
| `BackupFailed` | warning | [A copy failed](alert-backup-failed.md) |
| `BackupSlow` | warning | [A copy is slow](alert-backup-slow.md) |
| `BackupLarge` | warning | [A copy is large](alert-backup-large.md) |
| `AccountsDown` | critical | [The accounts do not answer](alert-accounts-down.md) |
| `AccountsAttacked` | critical | [Somebody attacks the accounts](alert-accounts-attacked.md) |
| `AccountsStrained` | warning | [The accounts limit who calls them](alert-accounts-strained.md) |
| `AccountsBroken` | critical | [The accounts refuse people because of a setting](alert-accounts-broken.md) |
| `AccountsEmailFailing` | warning | [The accounts cannot send an email](alert-accounts-email-failing.md) |
| `AlertmanagerUnreachable` | critical | [The alerts do not reach Alertmanager](alert-alertmanager-unreachable.md) |
| `EmailFailing` | critical | [The emails are refused](alert-email-failing.md) |
| `EmailOff` | warning | [No mail server is set](alert-email-off.md) |

## Which task is due?

| Task | Runbook |
| --- | --- |
| Look at everything each week, month and year | [Regular checks](regular-checks.md) |
| Restart the server | [Restart the server](restart-server.md) |
| Update Ubuntu | [Update Ubuntu](update-ubuntu.md) |
| Update k3s | [Update k3s](update-k3s.md) |
| Update a program of the cluster | [Update a component](update-component.md) |
| Replace `GH_PAT` | [Rotate the GitHub token](rotate-github-token.md) |
| Replace the key that signs | [Rotate the GPG key](rotate-gpg-key.md) |
| Replace the SSH key | [Rotate the SSH key](rotate-ssh-key.md) |
| Replace the credentials of OVHcloud and of the bucket | [Rotate the OVHcloud credentials](rotate-ovhcloud-credentials.md) |
| Replace the key that unlocks OpenBao | [Rotate the seal key](rotate-seal-key.md) |
| Add or remove a device of the VPN | [VPN](vpn.md) |
| Renew the intermediate of step-ca, every two years | [Internal certificates](internal-authority.md) |

## Can a pipeline do it?

The line "Pipeline" of each page says it, and why. See [Run a runbook from GitHub](../operations/run-a-runbook.md).

## How sure is a page?

Each page has an identifier, `RB-` and the name of its file, which does not change: use it in a report, with the
commit of the page that you followed. Its line "Last verified" says how sure it is. The words mean:

- **Verified**: it was done, and the page says when, or by which test of `tests/`. A test runs in a
  throwaway cluster, not in production.
- **Deduced**: it follows from the code or from the documentation of the program. Nobody tried it here.
- **Estimated**: a duration that nobody measured.
- **Not possible today**: something is missing, and the page says what.

After you follow a page for real, change this line in a pull request: the date, how, and how long it took.
Stop and think again when a command does not show what the page says.

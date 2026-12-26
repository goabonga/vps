# Regular checks

**Until a [mail server is given](../operations/alerts.md), nothing sends an alert: these minutes are the monitoring.** After
it, they are what sees that the emails stopped. [Connect](index.md#connect) first.

| | |
| --- | --- |
| Identifier | `RB-regular-checks` |
| Use it when | each Monday, each first Monday of the month, each January |
| Who, access | the owner, with SSH on the server and GitHub |
| Pipeline | [`diagnose`](../operations/run-a-runbook.md) for the weekly ones, with an approval |
| Impact | none, everything here only reads |
| Duration | 5 minutes a week, 30 a month, half a day a year, estimated |
| Last verified | deduced: the rhythm is a proposal |

## Check first

The [three addresses](site-or-api-down.md) answer 200.

## Steps

### Each week

```sh
df -h /; free -m; uptime
kubectl -n flux-system get kustomizations,helmreleases | grep -v True
kubectl get certificates --all-namespaces | grep -v True
kubectl get pods --all-namespaces | grep -v -E 'Running|Completed'
```

From GitHub, `gh workflow run runbook -f runbook=diagnose -f environment=production` runs these ones instead. They show
names and states only, since the result is public:

```sh
df -h /
free -m
kubectl get --raw=/readyz
kubectl -n flux-system get gitrepositories,ocirepositories,kustomizations,helmreleases \
  -o custom-columns='KIND:.kind,NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,REASON:.status.conditions[?(@.type=="Ready")].reason'
kubectl get certificates --all-namespaces \
  -o custom-columns='NAMESPACE:.metadata.namespace,NAME:.metadata.name,READY:.status.conditions[?(@.type=="Ready")].status,END:.status.notAfter'
kubectl get pods --all-namespaces \
  -o custom-columns='NAMESPACE:.metadata.namespace,NAME:.metadata.name,PHASE:.status.phase,READY:.status.containerStatuses[*].ready,RESTARTS:.status.containerStatuses[*].restartCount,WAITS:.status.containerStatuses[*].state.waiting.reason'
```

What to look for:

- Only the headers are left: all is well. A line leads to the [table of the symptoms](index.md#what-do-you-see).
- The [alerts](../operations/daily.md#look-at-the-alerts).
- On GitHub: the open issues, the pull requests of deployments, and the weekly runs `ci`, `ansible-plan` and
  `terragrunt-plan`. A plan that shows a change that nobody made is a question to answer.

### Each month

- [Update Ubuntu](update-ubuntu.md), and restart if it asks for it.
- The new versions that the pipelines [propose](../operations/updates.md) and that still wait, for their vulnerabilities.
- The devices of the VPN that nobody uses: `ssh vpn@<server> list` shows when each was last seen.
- The logins: `last -a | head -20`.
- The space that each volume takes: [The disk fills up](alert-disk-almost-full.md#check-first).
- The [copies of the data](../operations/backup.md): `scripts/backup.py restore production <name>
  --dry-run`, for `postgresql` then `openbao`. It gets the last copy and checks it, and changes nothing.

### Each year

- One [rehearsal of the PRA](../continuity/exercises.md), at least.
- The copies of the keys: [open them, and compare them](../operations/local-secrets.md#check-a-copy) with the real
  ones. `postgresql.key` is the one that nobody can make again.
- The [private sheet](../continuity/private-sheet.md) and the envelope: are the names, addresses and codes still right?
- New [SSH key](rotate-ssh-key.md) and [credentials of OVHcloud](rotate-ovhcloud-credentials.md).
- The invoices of OVHcloud, the domain name and its renewal: a card that ends stops everything.

### The dates that nothing announces

| What ends | When | Runbook |
| --- | --- | --- |
| The intermediate of step-ca | December 2028. Do it in the autumn | [Internal certificates](internal-authority.md) |
| The key that signs the commits | 12 July 2030 | [Rotate the GPG key](rotate-gpg-key.md) |
| The certificates of the VPN, the one of its server too | 10 years after they were made, so from 2036 | no procedure for the server |
| The domain name, the offer of the server | see the control panels | |

## It worked when

There is nothing left to explain.

## Go back

Nothing to undo.

## If it fails

Open an issue, without any address nor log: the repository is public.

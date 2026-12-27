# Run a runbook from GitHub

The workflow `runbook` runs some [runbooks](../runbooks/index.md) without an SSH key on your computer. **Each run waits for
the approval of the owner**, and shows its plan first: it changes nothing unless you say so.

It was never run on production. Its steps are tested in a throwaway cluster.

## Run one

On GitHub, *Actions*, *runbook*, *Run workflow*, or:

```sh
gh workflow run runbook -f runbook=diagnose -f environment=production
gh workflow run runbook -f runbook=restart -f environment=production -f component=api
gh workflow run runbook -f runbook=restart -f environment=production -f component=api -f dry_run=false
```

Then approve it on the page of the run, *Review deployments*.

| Runbook | What it does | Changes |
| --- | --- | --- |
| `diagnose` | the disk, the memory, Flux, the certificates, the pods | nothing |
| `restart` | restarts a component, and waits until it is ready | the service stops for some seconds |
| `go-back` | opens the pull request that puts a component back as an earlier release had it | nothing before [the usual deployment](deploy.md#merge-and-approve). With `vps-bdd` and `vps-auth-tables`, that one [undoes migrations](../runbooks/go-back.md#the-tables) |

- **A restart waits for the deployments**, and they wait for it, even while it waits for its approval. What only reads
  waits for nothing.
- The output is public: it holds names and states. It never holds a message of a program, which could name anything. Read
  those on the server.
- The page of each run says who started it, who started it again, when, from which commit, and the result. GitHub keeps the
  logs for 90 days by default: copy what must last in the [sheet](../continuity/exercises.md#the-sheet).

## What stays by hand

The line "Pipeline" of each runbook says why. The reasons are always the same: a key that must never reach GitHub, a
decision, a danger for the data, or the pipelines themselves that do not work.

**Restoring PostgreSQL or OpenBao** is among them: it needs the key that opens the copies. A pipeline that holds it would give
the data to whoever controls the repository.

## Who may run one

The owner, and the logins of the variable `RUNBOOK_OPERATORS`. The workflow checks the person who starts the run and the
person who starts it again, in a first job without any secret, then once more before the secrets are used.

**This list is a fence, not a wall.** In a repository of a personal account, a collaborator can write:

| A collaborator can | Then what protects production |
| --- | --- |
| [change the variable](https://docs.github.com/en/rest/actions/variables), and add a login | the approval of the owner |
| change the workflow on a branch, without the check | the environment `runbooks-production` only gives its secrets to `main` |
| merge into `main` a change of the workflow: no ruleset asks for a review | the approval of the owner. **Read what `main` holds before you approve** |
| write a workflow on a branch that reads `GH_PAT` and the GPG key, which are secrets of the repository | **nothing.** The runbooks do not change it |

The last line is true today, without the runbooks. So **do not add a collaborator only to run runbooks** before `GH_PAT`
and `GPG_*` have moved to environments, and `main` asks for a review of the owner. GitHub offers no right to start a
workflow without the one to write.

The approval is also given for a commit: GitHub runs again the same version when somebody starts a run again.

### Least rights

The environment holds the same SSH key as the deployments, which can do everything on the server. For a diagnosis it is too
much, and this is why a diagnosis also waits for an approval. A better way, **not built**: a second key, whose line in
`authorized_keys` forces one command that only knows the runbooks, as the [VPN](vpn.md) already does for its menu. A
limited account of Kubernetes would not be enough: the API is not open to the Internet, so SSH comes first.

## Turn it on

By the owner, once:

1. Create the environment, limited to `main`, with the approval of the owner:

    ```sh
    scripts/apply-environments.sh --check
    scripts/apply-environments.sh
    ```

2. Write its three secrets. The key is the one of the pipelines, see [Rotate the SSH key](../runbooks/rotate-ssh-key.md):

    ```sh
    gh secret set VPS_HOST --env runbooks-production
    gh secret set VPS_KNOWN_HOSTS --env runbooks-production
    gh secret set VPS_SSH_KEY --env runbooks-production < ~/.ssh/<the key of the pipelines>
    ```

3. Start with `diagnose`, then a dry run of `restart`.
4. Only to let somebody else start one: `gh variable set RUNBOOK_OPERATORS --body '<login>,<login>'`. Without it, only
   the owner may.

**Never store the secrets before the environment exists with its rules**: `gh secret set --env` fails without it, and an
environment that a workflow creates by its name has no protection.

To turn it off: `gh workflow disable runbook`.

## Add a runbook

1. Write its page in `docs/runbooks/` first, with commands that work by hand.
2. Add `scripts/runbooks/<name>.yaml`: the page, the values allowed for `component`, and the same commands. A step is to
   `read`, to `change`, or to `wait`. The header of `scripts/runbook.py` has the format.
3. Add its name to the `options` of `.github/workflows/runbook.yml`. There is no job to write.

The tests refuse a command that the page does not show, a name that is missing from the workflow, and a page that does not
name its pipeline. Never add a free text as a parameter: only a list of values.

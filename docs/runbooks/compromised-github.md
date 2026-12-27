# GitHub is compromised

**First, from a computer that you trust: revoke. In the settings of the GitHub account, delete the personal access
tokens, close the other sessions, change the password and check the second factor.**

| | |
| --- | --- |
| Identifier | `RB-compromised-github` |
| Use it when | `GH_PAT` or a login leaked, or there is a commit, a run or a setting that nobody can explain |
| Who, access | the owner of the GitHub account, with its second factor |
| Pipeline | by hand: the pipelines are what is in doubt |
| Impact | none for the visitors at once. No deployment until the end |
| Duration | half a day to a day, estimated |
| Last verified | never |

A token that may write in the repository may also change its workflows. So after a leak, **consider that every secret of
the pipelines is known**, and not only the token.

## Check first

Stop the cluster from following GitHub, on the [server](index.md#connect). What runs goes on:

```sh
kubectl -n flux-system patch gitrepository cluster --type=merge -p '{"spec":{"suspend":true}}'
```

Then refuse the applies that wait, on their pages: `gh run list --status waiting`.

## Steps

1. Look at what changed:

    ```sh
    git fetch --all --prune
    git log --format='%h %G? %an %ad %s' --since='<date>' origin/main origin/ansible/production origin/kubernetes/production origin/terragrunt/production
    git log --format='%h %an %s' --since='<date>' --all -- .github scripts
    gh run list --limit 50
    gh secret list; gh api repos/{owner}/{repo}/keys; gh api repos/{owner}/{repo}/collaborators --jq '.[].login'
    scripts/apply-environments.sh --check
    ```

    Look also at the security log of the account, the applications, the webhooks and the rulesets.

2. Was something applied? Compare the dates of the runs `*-apply` with what you did yourself. A run that you did not
   approve: go to [The server is compromised](compromised-server.md) too.
3. Replace what the pipelines held, in this order:
    1. [the SSH key](rotate-ssh-key.md): it opens the server;
    2. [the credentials of OVHcloud](rotate-ovhcloud-credentials.md);
    3. [the GPG key](rotate-gpg-key.md), and then remove the old one from Flux at once;
    4. [the token](rotate-github-token.md), when the rest is clean.
4. Undo the unwanted commits with a pull request, put the settings back with `scripts/apply-environments.sh` and
   `scripts/apply-rulesets.sh`.
5. The images: compare what [the attestations](../operations/deploy.md#check-where-an-image-comes-from) say with the
   releases that you know. The cluster runs digests, so a tag that was moved changes nothing in it.
6. Let Flux read again: the first command, with `false`.

## It worked when

`gh workflow run token`, then a plan of each layer, are successes, and each one shows only what you expect.

## Go back

None: a secret that was revoked stays so.

## If it fails

The account is not yours anymore: [PRA, GitHub is lost](../continuity/disaster-recovery.md#5-github-is-lost).

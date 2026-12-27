# Rotate the GitHub token

**First: is it leaked, or only old? Leaked: revoke it now in the settings of your GitHub account, and go to
[GitHub is compromised](compromised-github.md).**

| | |
| --- | --- |
| Identifier | `RB-rotate-github-token` |
| Use it when | the issue "GH_PAT must be renewed" is open, 14 days before the end, or the pipelines are refused |
| Who, access | the owner of the GitHub account |
| Pipeline | by hand: a pipeline must not hold what makes tokens. `token` checks the result each day |
| Impact | none before the end of the token. Then nothing can be released nor deployed. What runs goes on |
| Duration | 5 minutes, estimated |
| Last verified | deduced from the workflow `token`, which checks the result |

## Check first

```sh
gh workflow run token && sleep 30 && gh run list --workflow token --limit 1
```

Its summary says until when the token is valid.

## Steps

1. In the settings of GitHub, *Developer settings*, *Personal access tokens*: create a token for this repository alone,
   which may write its contents, pull requests, issues and workflows. The pipelines also use it to pass over the rules of
   the branches, as an administrator. Choose an end, and write it in your calendar.
2. Store it. The command asks for the value, which stays out of the history of the shell:

    ```sh
    gh secret set GH_PAT
    ```

3. Check it: `gh workflow run token`.
4. Delete the old one in the same settings.
5. Start again what had failed, `main` first: `gh run rerun <id> --failed`.

## It worked when

The run `token` says `valid`, and closed the issue.

## Go back

As long as the old one is not deleted, put it back with the same command.

## If it fails

A push that is refused although the token is valid means that a right is missing: compare with
[Secrets](../reference/github.md#secrets).

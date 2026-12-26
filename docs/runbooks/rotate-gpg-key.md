# Rotate the GPG key

**First: the order matters. Flux must trust the new key before anything is signed with it. Otherwise nothing can be
deployed to the cluster.**

| | |
| --- | --- |
| Identifier | `RB-rotate-gpg-key` |
| Use it when | the signing key ends on **12 July 2030**, or leaked |
| Who, access | the owner, with both keys, GitHub, and the right to approve |
| Pipeline | by hand: the private key comes from the computer of the owner |
| Impact | none for the visitors. A mistake blocks the deployments, not what runs |
| Duration | half a day, estimated: two deployments of Ansible and one of Kubernetes |
| Last verified | that Flux refuses the other keys: `tests/flux`. The rotation was never done |

## Check first

```sh
gpg --show-keys inventories/signing-key.asc           # the key that Flux trusts, and its end
gh run list --status in_progress --limit 5            # wait: nothing must be deployed meanwhile
```

If the key **leaked**, first stop Flux from reading anything new, on the [server](index.md#connect):

```sh
kubectl -n flux-system patch gitrepository cluster --type=merge -p '{"spec":{"suspend":true}}'
```

## Steps

1. Make the new key, with a passphrase, for the same e-mail address: `gpg --full-generate-key`. To only move the end of
   the existing key, extend it with `gpg --edit-key`, and follow steps 2 to 4 with this one key.
2. Add its public half to your GitHub account, and keep the old one there: the old commits need it.
3. Export **both keys in one block**, then deploy Ansible:

    ```sh
    gpg --armor --export <old key> <new key> > inventories/signing-key.asc
    grep -c 'BEGIN PGP' inventories/signing-key.asc       # must print 1
    ```

    A second block pasted after the first one would be ignored, deduced from how the library of Flux reads a file.

4. Once Ansible has applied it, and not before, change the secrets:

    ```sh
    gpg --armor --export-secret-keys <new key> | gh secret set GPG_PRIVATE_KEY
    gh secret set GPG_PASSPHRASE
    ```

5. Release and deploy a change of `kubernetes/`. The branch `kubernetes/production` then ends with a commit of the new
   key.
6. Only then remove the old key: export the new one alone in the same file, and deploy Ansible again.
   [Copy the new key](../operations/local-secrets.md) to your safe place.

## It worked when

After step 5, this is ready, and `gh run list --workflow kubernetes-apply --limit 1` is a success:

```sh
kubectl -n flux-system get gitrepository cluster
```

## Go back

Until step 6, put the old key and its passphrase back in the two secrets.

## If it fails

`GitRepository/cluster` speaks of the signature: Flux does not have the key that signed the last commit of
`kubernetes/production`. Correct `inventories/signing-key.asc` and deploy Ansible, which does not need Flux. If you had
suspended the repository, the same command with `false` starts it again.

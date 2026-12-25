# Keys and certificates

## What renews itself, and what does not

| What | Lasts | Renewed by |
| --- | --- | --- |
| Certificates of the services | 24 hours | cert-manager, 8 hours before the end |
| Certificate of the public names | decided by Let's Encrypt | cert-manager |
| Intermediate of step-ca | **2 years** | **you**, `scripts/step-ca.py renew` |
| Root of step-ca | 20 years | you: no procedure exists |
| Authority of the VPN | 7300 days | you: no procedure exists |
| Certificates of the VPN | 3650 days | you, `ssh vpn@<server> renew <device>` for a device |
| `GH_PAT` | what you chose | you. An issue opens 14 days before |
| Credentials of OVHcloud and of the bucket | no end | you, see [OVHcloud](ovhcloud.md#renew-the-credentials) |

> Nothing warns you when the intermediate of step-ca is about to expire. The one of production was made
> in December 2026: put a reminder for the autumn of 2028.

## The internal authority

Once per environment, before it can run `step-ca`, make its keys from the computer that keeps the root. It
needs the [command of Smallstep](https://smallstep.com/docs/step-cli/installation):

```sh
export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
scripts/step-ca.py init <env>
```

It asks for a password for the key of the root, puts the Secrets of step-ca in the cluster, and prints two
public settings. Run again, the script changes nothing. Until Flux has these settings, step-ca does not
start, nor anything that waits for it:

- **production** has them in Git: put `step_ca_root` in `kubernetes/environments/production/step-ca.yaml`, and
  both in `step-issuer.yaml`;
- **development** reads them in its cluster, since each VM has its own authority. The script puts them in the
  ConfigMap `step-ca-settings` of `flux-system`: there is nothing to commit.

Every two years, sign a new intermediate with the same root. Nothing else has to trust something new, and
what the previous one signed stays valid:

```sh
scripts/step-ca.py renew <env>
```

## The keys of OpenBao

After the internal authority, make them on your computer too:

```sh
scripts/openbao.py init <env>   # makes seal.key, and its Secret in the cluster
```

Set `openbao_replicas` to `"1"` in `kubernetes/environments/<env>/openbao.yaml`. Once OpenBao runs, call the
same command again: it makes `recovery.key`.

- `seal.key` unlocks OpenBao when it starts. The cluster has it in a Secret. **Without it, the data and
  its backups are lost.**
- `recovery.key` gives a root token back to someone who lost access.

They are not encrypted, in `~/.local/share/goabonga-vps/openbao/<env>/`: see [Backup](backup.md).

## Renew a certificate now

A certificate is made again when its Secret goes away. This is not a procedure of the repository, whose
tests renew certificates in another way: not verified in production.

```sh
kubectl -n <namespace> delete secret <service>-tls
```

## Rotate a secret of an application

Write the new value over the old one. External Secrets copies it within its interval:

```sh
scripts/openbao.py put <namespace>/<service> <name>
```

## Rotate the credentials of the pipelines

| Secret | How |
| --- | --- |
| `GH_PAT` | create a new token, `gh secret set GH_PAT`, then `gh workflow run token` checks it |
| `VPS_SSH_KEY` | add the new public key on the server, change the secret in the three environments, then remove the old one |
| `GPG_PRIVATE_KEY`, `GPG_PASSPHRASE` | the new key must sign the commits **and** be trusted by Flux first: add its public half to `inventories/signing-key.asc` and deploy Ansible before you change the secrets |
| `AWS_*`, `OVH_*` | see [OVHcloud](ovhcloud.md#renew-the-credentials) |

The repository has no tested procedure for the second and the third.

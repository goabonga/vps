# Backup and recovery

**Nothing is backed up automatically.** This page says what a lost server would cost, and what to copy by
hand.

## Keep a copy of these

| What | Where it is | If it is lost |
| --- | --- | --- |
| Root of the internal authority, and its password | `~/.local/share/goabonga-vps/step-ca/<env>/` and your password manager | a new authority: every service must trust a new root |
| Keys of OpenBao | `~/.local/share/goabonga-vps/openbao/<env>/`, **not encrypted** | without `seal.key`, the secrets and any backup of them cannot be read |
| Credentials of OVHcloud and of the states | `infra/.env` | make them again with an administrator access |
| Key that signs the commits, and its passphrase | your keyring, and the GitHub secrets, which cannot be read back | a new key, that Flux and GitHub must trust |
| SSH key of the server | `~/.ssh/ovh_vps` | the rescue mode of OVHcloud |
| Authority and devices of the VPN | `/etc/openvpn/goabonga-vps`, on the server | create every device again |

Encrypt the copies, and keep them out of both the server and the computer.

A copy of the VPN, from your computer. It holds private keys:

```sh
ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo tar -C /etc/openvpn -cz goabonga-vps > vpn.tar.gz
```

The repository has no procedure to restore it: not verified.

## What Git and the bucket give back

- The configuration of everything, from the repository.
- The states of Terraform. The bucket keeps their previous versions.
- The images and the charts, from their registries.

## What is lost with the server

- PostgreSQL: the database. It has no table for the application yet. **It needs a backup before the first
  real data.**
- OpenBao: the secrets of the applications. The list is empty today.
- Redis: the tasks that wait.
- Loki and Prometheus: the logs and the measures.

## Rebuild the server

Not verified as a whole: no test does it from end to end. The parts are known, and the order follows from
what each one waits for.

1. Reinstall Ubuntu 26.04 from the control panel of OVHcloud, with the same SSH key.
2. Change `VPS_KNOWN_HOSTS` in the three GitHub environments: the host key is new. If the address
   changed, change `VPS_HOST` and the DNS records too.
3. Run `ansible-plan` by hand (`gh workflow run ansible-plan`), merge and approve its deployment. The
   server gets k3s, Cilium and Flux, which starts to apply the release of `kubernetes/production`.
4. `scripts/step-ca.py init production`: it makes a new intermediate from the **same** root. The key of
   step-issuer is new, so `step_ca_key_id` changes: put the printed value in
   `kubernetes/environments/production/step-issuer.yaml`, and deploy.
5. Move the old `recovery.key` of OpenBao away, since it belongs to the lost one and the script refuses it.
   Then `scripts/openbao.py init production` puts the same `seal.key` back. Call it again once OpenBao
   runs, for a new recovery key.
6. Write the secrets of the applications again, and create the devices of the VPN again.

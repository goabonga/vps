# First deployment

From nothing to a server that runs everything, in the order that the parts need.

> The production server was built step by step, as the repository grew. This page puts these steps in one
> order. **As a whole, it is not verified on a new account.**

## What to change first

The repository describes one server, with its names. To run your own, fork it, then change:

| What | Where |
| --- | --- |
| The public names | `kubernetes/environments/production/`: `gateway.yaml`, `gateway-vpn.yaml`, `grafana.yaml`, `vps-api.yaml`, `vps-ssr.yaml`, `step-ca.yaml`. In the VPN: `openvpn.yml` and `dns.yml` in `inventories/<env>/group_vars/all/` |
| The authority and its settings | `step-ca.yaml` and `step-issuer.yaml` of the same directory. Give `--domain` to `scripts/step-ca.py` |
| The repository that Flux follows | `inventories/<env>/group_vars/all/flux.yml` |
| The collection that production pins | `inventories/production/requirements.yml` |
| The key that Flux trusts | `inventories/signing-key.asc` |
| The images and the charts | `application/*/multicz.component.toml`, `application/*/charts/`, `kubernetes/components/vps-*/source.yaml` |
| The server | `infra/configs/production/config.yaml` |
| Who approves | `.github/environments/*.json` |

## 1. The server

1. Make a key pair for it:

    ```sh
    ssh-keygen -t ed25519 -C "ovh-vps" -f ~/.ssh/ovh_vps
    ```

2. Add the public key, `~/.ssh/ovh_vps.pub`, to the SSH keys of your account in the control panel of
   OVHcloud.
3. Install the server with **Ubuntu 26.04** and this key. Without the key, copy it afterwards with the
   password that OVHcloud sent: `ssh-copy-id -i ~/.ssh/ovh_vps.pub ubuntu@<server>`.
4. Check:

    ```sh
    ssh -i ~/.ssh/ovh_vps ubuntu@<server>
    ```

5. Create the DNS records of the public names. They must all lead to the server: Let's Encrypt checks each
   of them.

## 2. GitHub

Follow [GitHub](../reference/github.md), in this order:

1. the environments, with `scripts/apply-environments.sh`;
2. the secrets of the repository, then the `VPS_*` ones of the environments;
3. the rulesets, with `scripts/apply-rulesets.sh`;
4. the branches `terragrunt/production` and `ansible/production` at the first commit, and
   `kubernetes/production` at a release. **Ansible needs the last one**: it reads there the versions of
   Cilium and Flux.

## 3. The storage of the states

Follow [OVHcloud](../operations/ovhcloud.md): the credentials, an administrator token, the bootstrap, then
`infra/scripts/push-secrets.sh`, which gives the pipelines their accesses. Import the server at the end.

## 4. Terragrunt, then Ansible

Once the workflow `main` has tested and released, it starts the plans, and each opens a pull request. The
two do not depend on each other, but merge the one of Terragrunt first: it is small, and shows that the storage works.

[Merge and approve](../operations/deploy.md#merge-and-approve) them one at a time. Ansible sets the system,
then installs k3s, Cilium and Flux. At the end the node is ready, and Flux applies the release of
`kubernetes/production`.

## 5. The keys of the cluster

Now that the cluster exists, make its [internal authority](../operations/certificates.md#the-internal-authority)
and its [keys of OpenBao](../operations/certificates.md#the-keys-of-openbao). Put the values that they print in
`kubernetes/environments/production/`.

Until then most components wait for `step-ca`. This is expected.

## 6. Kubernetes

The change of the settings makes a release, and its pull request. Merge and approve it. Flux has 15 minutes to
finish: the first time, the images make it longer. If the time is over but the components go on starting, run the
failed job again.

Then call `scripts/openbao.py init production` once more, for the recovery key.

## 7. Check, and keep the keys

- `https://<your name>` shows the page, and the page shows the version of the api.
- Every line is ready in [`kubectl -n flux-system get kustomizations`](../operations/daily.md#is-everything-deployed).
- Create your first device of the [VPN](../operations/vpn.md).
- **Copy the keys to a safe place**: see [Copy the local secrets](../operations/local-secrets.md).

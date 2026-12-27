# Daily commands

## Reach the cluster

The API of the cluster is closed to the Internet. The simplest way is through SSH, on the server:

```sh
ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl get pods --all-namespaces
```

On the development VM: `scripts/dev-vm.sh ssh sudo k3s kubectl get pods --all-namespaces`.

The other examples only write `kubectl`. The API also answers in the VPN, at `10.8.0.1:6443`: its
certificate has this address. The repository has no procedure to make a personal access for it.

## Is everything deployed?

```sh
kubectl -n flux-system get kustomizations,helmreleases
```

Each line must be `True` in the column `READY`. The message says what a component waits for.

## Open Grafana

Only a device of the VPN reaches Grafana, at `https://<grafana_name>`, the name in
`kubernetes/environments/<env>/grafana.yaml`. The computer must know [where it is](vpn.md#open-a-page-of-the-vpn), and
[trust it](vpn.md#trust-the-pages-of-the-vpn). Choose "Sign in with Accounts": your account needs
[a role](accounts.md#let-somebody-in-grafana).

When the accounts do not answer, or before the first one exists, log in as `admin` in the form. Its password changes
with each pod:

```sh
kubectl -n monitoring exec deployment/grafana -c grafana -- \
  cat /run/secrets/grafana/admin-password; echo
```

Without the VPN, only `admin` enters: open a tunnel with an access to the cluster from your computer, then go to
<https://localhost:3000>. The browser warns about the certificate, which comes from the internal authority.

```sh
kubectl -n monitoring port-forward service/grafana 3000
```

> With `kubectl` run through SSH, the port opens on the server and not on your computer. Forward it
> too: `ssh -L 3000:localhost:3000 ubuntu@<server> sudo k3s kubectl -n monitoring port-forward
> service/grafana 3000`. This variant is not verified.

It opens on the page Overview, which leads to [the others](../reference/components/grafana.md#dashboards).
A dashboard changed in the pages is lost: [keep it in the repository](extend.md#add-a-dashboard).

## Look at the alerts

They are in Grafana, or in Prometheus, asked with its own certificate:

```sh
kubectl -n monitoring exec prometheus-0 -- promtool query instant \
  --http.config.file=/etc/prometheus/probe.yaml https://localhost:9090 'ALERTS'
```

They are also [sent by email](alerts.md), once a mail server is set. When the emails themselves do not work, only
this says so: look from time to time. Each one has its [runbook](../runbooks/index.md#which-alert-is-it).

## Look into the database

The superuser only works from inside of the pod:

```sh
kubectl -n postgresql exec -it postgresql-1 -c postgres -- psql vps
```

## See what an environment runs, without a cluster

```sh
uv run scripts/kubernetes-render.py HEAD production
```

It needs `kubectl` on the computer, for its kustomize.

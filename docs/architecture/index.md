# Architecture

One server, four layers. Each layer has one tool, and each tool stops where the next one starts.

| Layer | Tool | Directory | What it owns |
| --- | --- | --- | --- |
| Resources | OpenTofu and Terragrunt | `infra/` | the server at OVHcloud, its reverse DNS, the storage of the states |
| System | Ansible | `roles/`, `playbooks/`, `inventories/` | the kernel, SSH, the firewall, the VPN, k3s |
| Cluster | Flux | `kubernetes/` | what runs in Kubernetes, with its versions and its settings |
| Application | Docker images and Helm charts | `application/` | the api, the page, the worker |

```mermaid
flowchart TB
  subgraph server["The server: 4 vCPU, 8 GB, Ubuntu 26.04"]
    system["kernel, SSH, firewall, OpenVPN"]
    subgraph k3s["k3s, one node"]
      cilium["Cilium: network, policies, gateway"]
      flux["Flux"]
      identity["step-ca, cert-manager:<br>certificates"]
      data["PostgreSQL, Redis, OpenBao"]
      watch["Alloy, Prometheus, Loki, Grafana"]
      app["migrations, api, page, worker"]
    end
  end
  tofu["OpenTofu"] --> server
  ansible["Ansible"] --> system
  ansible --> k3s
  ansible -- "installs once" --> cilium
  ansible -- "installs once" --> flux
  flux -- "applies kubernetes/" --> k3s
```

## Where Ansible stops

Flux cannot start without a network, and cannot install itself. So in a new cluster, Ansible
installs Cilium and Flux, from the very files that Flux applies. Flux then takes over both, without a
restart of Cilium, and the roles never change them again.

After that, a new version of Cilium, Flux or any program of the cluster is a change of
`kubernetes/`. A new version of k3s is a change of the inventory.

## What starts when

Each component names the ones it waits for. The order that results, without the arrows that others
already imply:

```mermaid
flowchart LR
  flux --> cilium
  cilium --> cloudnative-pg
  gateway-api --> cilium
  cilium --> cert-manager
  cert-manager --> gateway --> letsencrypt
  letsencrypt --> gateway-vpn --> grafana
  external-secrets --> grafana
  step-issuer --> gateway-vpn --> vps-auth
  gateway-vpn --> external-dns
  external-secrets --> vps-auth
  postgresql --> vps-auth
  cilium --> step-ca --> step-issuer
  cert-manager --> step-issuer
  step-issuer --> redis --> vps-run
  step-issuer --> postgresql
  cloudnative-pg --> postgresql
  step-issuer --> openbao --> external-secrets
  step-issuer --> prometheus
  step-issuer --> loki
  prometheus --> alloy
  loki --> alloy
  prometheus --> grafana
  loki --> grafana
  gateway --> vps-api
  postgresql --> vps-bdd --> vps-api
  gateway --> vps-ssr
  step-issuer --> vps-ssr
  cilium --> agent-sandbox --> openshell
  cert-manager --> openshell
```

`step-ca` is the one to watch: without its keys, which come from the owner's computer, nearly
nothing else starts.

## One of everything

There is one server, so each program runs once and keeps its data on the local disk. A restart of a
pod is a short outage of its service, and a lost disk is a loss of the data: see
[what is missing today](../limits.md).

## The two environments

| | development | production |
| --- | --- | --- |
| Host | a virtual machine on your computer | the server |
| Roles | the ones of the working tree | a pinned release of the collection |
| Flux follows | the branch `main` | the branch `kubernetes/production` |
| Names | `vps.test`, self-signed | `goabonga.com`, Let's Encrypt |
| Only there | [sandboxes for AI agents](../reference/components/openshell.md) | |
| Deployed by | you | the pipelines, after an approval |

Next: [network](network.md), [identity](identity.md), [secrets](secrets.md),
[observability](observability.md), [data](data.md), [application](application.md),
[accounts](accounts.md).

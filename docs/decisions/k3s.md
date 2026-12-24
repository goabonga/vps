# k3s, one node, without its network parts

## Context

The cluster has one node, the server itself. k3s is a whole Kubernetes in one program, but it
also brings a network, a proxy and an entrance, which Cilium provides too. The history does not
compare k3s with other ways to run Kubernetes.

## Choice

k3s runs alone, and Cilium gives what is turned off: flannel, kube-proxy, the network policies,
ServiceLB, Traefik and the Gateway API. The role installs a pinned program, without the
installation script.

## Consequences

- The node is not ready until Cilium runs, so Ansible must install Cilium.
- The containers keep running while k3s restarts.
- There is one node: a restart of the server stops everything.

Pull requests: [#50](https://github.com/goabonga/vps/pull/50).

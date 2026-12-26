# k3s

Runs a Kubernetes cluster of one node with [k3s](https://k3s.io). The role downloads the program,
checks its SHA-256 and writes its own service: no installation script runs on the host.

What k3s would bring for the network is off: flannel, kube-proxy, the network policies,
ServiceLB, Traefik and the Gateway API. Cilium gives all this, so **the node is not ready until
the [cilium](cilium.md) role has run**. CoreDNS, the local storage and metrics-server stay.

- The secrets of the cluster are encrypted on the disk.
- The file of the administrator, `/etc/rancher/k3s/k3s.yaml`, is for root only.
- The API listens on the port 6443, which the firewall closes to the Internet. Its certificate
  is also valid for `10.8.0.1`, the address of the server in the VPN.
- The containers keep running while k3s restarts.
- k3s only uses IPv4 with the Internet (`IPAddressDeny=2000::/3` in its service). The registry
  `registry.k8s.io` answered 403 to the production server over IPv6, and an image never
  came ([#87](https://github.com/goabonga/vps/pull/87)). The rest of the server keeps IPv6.

The program is for amd64.

## Variables

<!-- BEGIN role k3s -->

### `k3s_enabled`

bool, `false` by default.

- Whether the role runs the cluster.
- Setting it back to false leaves a running cluster in place.

### `k3s_version`

str, `"v1.37.4+k3s1"` by default.

- The release of k3s. The containers keep running while it changes.

### `k3s_checksum`

str, `"ad6b0a993104a25431e33689048daa021c446e0dbe084da22ab3efe4cea65107"` by default.

- The SHA-256 of the `k3s` file of this release, for amd64.

### `k3s_api_names`

list of str, `[]` by default.

- The names and addresses that the API is reached at, besides the ones of the host, added to its certificate.

<!-- END -->

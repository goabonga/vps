# cilium

Installs Cilium and the definitions of the Gateway API in the cluster of the [k3s](k3s.md) role.
Nothing runs in a cluster without a network, Flux included, so Ansible must do it the first time.

It does so once. When the cluster has Cilium already, the role changes nothing, whatever its
variables, and only checks that the node is ready. Flux then upgrades Cilium.

The versions and the settings are not in the inventory. It reads them in the files of
`kubernetes/` that Flux applies, so a new cluster starts with what Flux wants:

- in development, the files of the working tree;
- in production, the files of the branch `kubernetes/production`. Run `git fetch` first.

Helm is only used from a temporary directory, which is then removed.

## Variables

<!-- BEGIN role cilium -->

### `cilium_enabled`

bool, `false` by default.

- Whether the role installs Cilium when the cluster does not have it.

### `cilium_url`

str, `""` by default.

- The address of the chart, such as `oci://quay.io/cilium/charts/cilium`. The registry must serve it without a token. Required to install.

### `cilium_digest`

str, `""` by default.

- The chart to install, as its digest, such as `sha256:...`. Required to install.

### `cilium_values`

dict, `{}` by default.

- The values of the chart.

### `cilium_gateway_api_url`

str, `""` by default.

- The HTTPS address of the Git repository of the Gateway API. Required to install.

### `cilium_gateway_api_commit`

str, `""` by default.

- The commit of this repository whose standard definitions are installed. Required to install.

<!-- END -->

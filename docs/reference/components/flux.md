# flux

Reads the Git and OCI repositories, applies their files and installs the Helm charts.

<!-- BEGIN component flux -->

|  |  |
| --- | --- |
| Runs | flux-manifests `v2.10.2` |
| Waits for | nothing |
| When its files go away | it stays in the cluster |
| Files | [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/flux/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/flux/source.yaml) |

<!-- END -->

The [flux](../roles/flux.md) role installs it once, then Flux upgrades itself from these files.

Only three controllers run: source, kustomize and helm. The other parts are deleted by patches:

- Nothing sends an event to the notification controller, since it is not installed. When it was
  still named, each controller waited about 15 seconds for every event, and a change took minutes
  ([#66](https://github.com/goabonga/vps/pull/66)).
- The digest of a chart is not added to its version (`DisableChartDigestTracking`). Otherwise
  Cilium would restart, for a new label only, when Flux takes it over from the role.

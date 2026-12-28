# agent-sandbox

The definition of a sandbox for an AI agent, the controller that makes its pod and its volume, and the namespace where the sandboxes run.

<!-- BEGIN component agent-sandbox -->

|  |  |
| --- | --- |
| Runs in | development only |
| Runs | agent-sandbox `v1.0.15`, agent-sandbox-controller `v1.0.15` |
| Waits for | [`cilium`](cilium.md) |
| When its files go away | it stays in the cluster |
| Files | [`access.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/access.yaml), [`definitions.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/definitions.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/release.yaml), [`sandboxes.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/sandboxes.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/agent-sandbox/source.yaml) |

<!-- END -->

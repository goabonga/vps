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

[Agent Sandbox](https://github.com/kubernetes-sigs/agent-sandbox) is a project of Kubernetes. A `Sandbox` is one pod
that keeps its name and its volume, for a program that nobody trusts. [`openshell`](openshell.md) makes them, and this
component does nothing alone.

- **The controller only acts in the namespace `sandboxes`.** Its project gives it the right to create pods in the whole
  cluster, which is enough to read any secret. Here it has a Role in one namespace, with `--namespace=sandboxes`.
- **Its extensions are not installed**: the templates, the claims and the pools of sandboxes.
- It reaches the API and nothing else, and nothing reaches it.

## The namespace of the sandboxes

It is closed: no pod goes in or out until who makes the sandboxes opens something. Its pods follow the
strictest Pod Security level, `restricted`.

A sandbox is two pods, the agent and what watches it. All together may use:

| | At most |
| --- | --- |
| Pods | 4, so two sandboxes at the same time |
| Memory | 2 GiB requested, 3 GiB as limits |
| CPU | 1 requested |
| Volumes | 4, of 5 GiB each, 10 GiB in all |

A container that asks for nothing gets a limit of 512 MiB and one CPU, and none gets more than 2 GiB and two. This is in
`kubernetes/components/agent-sandbox/sandboxes.yaml`.

## A new version

The definition and the image of the controller are two pins, and two pull requests of the
[updates](../../operations/updates.md): merge them together. OpenShell says in its notes which release it needs.
Before v1.0.15 the controller could not be limited to one namespace.

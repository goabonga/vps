# openshell

The gateway of OpenShell: it starts AI agents in sandboxes, and only opens to each one the network and the credentials that its policy gives.

<!-- BEGIN component openshell -->

|  |  |
| --- | --- |
| Runs in | development only |
| Runs | openshell `0.1.14` |
| Waits for | [`cert-manager`](cert-manager.md), [`agent-sandbox`](agent-sandbox.md) |
| When its files go away | it stays in the cluster |
| Files | [`authority.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/authority.yaml), [`certificate.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/certificate.yaml), [`namespace.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/namespace.yaml), [`network.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/network.yaml), [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/openshell/source.yaml) |

<!-- END -->

[OpenShell](https://github.com/ai-openshell/openshell) runs an AI agent, or any program, in a sandbox: it cannot reach the
network by itself, and it asks another program, its supervisor, which reads the policy of the sandbox. Without a policy, it
reaches nothing.

```mermaid
flowchart LR
  owner["The owner<br>openshell, on a computer"] -- "port-forward,<br>client certificate" --> gateway
  subgraph one["namespace openshell"]
    gateway["gateway<br>policies, credentials"]
  end
  subgraph two["namespace sandboxes"]
    agent["agent"] -- "every connection" --> supervisor["supervisor"]
  end
  gateway -- "makes" --> two
  supervisor -- "its policy" --> gateway
  supervisor -- "80 and 443, what<br>the policy allows" --> web(("Internet"))
  gateway -- "anonymous counts" --> nvidia(("NVIDIA"))
```

It needs [`agent-sandbox`](agent-sandbox.md), which makes the pods and limits what they use.

## Use it

It is reached by a port-forward only: it has no name, no route, and is neither on the Internet nor in the VPN. Install the
[`openshell` command](https://github.com/ai-openshell/openshell/releases/tag/v0.1.14) of the same version, then copy the
certificate of the owner, once and after each renewal, every 60 days:

```sh
place=~/.config/openshell/gateways/vps/mtls
mkdir -p "$place" && chmod 700 "$place"
for file in ca.crt tls.crt tls.key; do
  kubectl -n openshell get secret owner-tls -o "jsonpath={.data.${file/./\\.}}" | base64 -d > "$place/$file"
done
chmod 600 "$place/tls.key"
```

```sh
kubectl -n openshell port-forward service/openshell 8080
```

```sh
openshell gateway add https://127.0.0.1:8080 --local --name vps
openshell sandbox create --name first --detach -- sleep infinity
openshell sandbox exec -n first -- bash
openshell sandbox delete first
```

## Who commands it

**Whoever has a client certificate of its authority, with every right.** OpenShell has no smaller role for a certificate, and
cannot revoke one: it stays good until it expires, 90 days at most. To refuse them all at once, replace the authority: delete
the secret `openshell-root-tls` of the namespace `cert-manager`, then the ones that it signed.

- Its authority is its own, in `authority.yaml`, and not [step-ca](step-ca.md): step-ca gives a certificate to every service.
- `CertificateRequestPolicy` objects say which names each namespace may ask for. In `sandboxes`, only a certificate that cannot
  be shown to the gateway: its secret is there to bring the root to the supervisors.
- **The [accounts](vps-auth.md) are not used.** Anybody may open an account, and their tokens carry no role that OpenShell
  could read: every account would have every right on the gateway. It would first take a role in the tokens, and
  the setting of OpenShell that asks for it.

## What a sandbox reaches

Two walls, one behind the other:

1. **The policy of the sandbox**, which OpenShell applies: a name, a port and a program, nothing by default.
2. **The network policies**, which Cilium applies, whatever OpenShell decides. The pod of the agent reaches its supervisor
   only. The supervisor reaches the gateway, the DNS of the cluster, and public addresses on the ports 80 and 443. It never
   reaches a private network, the server, the API, the VPN, or another service of the cluster.

An agent that is allowed to reach a site may send there what it knows: only open what it needs. The supervisor may ask the DNS
for any name.

## Credentials

None is set up. `openshell provider create` gives one to the gateway, which keeps it encrypted in its database, on its volume.
The agent sees a placeholder, and its supervisor puts the real value in the requests to the sites of the policy. The key of this
encryption is a secret of the same namespace: who reads both reads the credentials. OpenShell can also read them in a Vault, which
[OpenBao](openbao.md) could be. This is not set up nor tested.

The volume has no [backup](../../operations/backup.md).

## Telemetry

**It is on**: the gateway tells NVIDIA how OpenShell is used, in HTTPS, at `events.telemetry.data.nvidia.com`. The supervisors
send nothing there, they give their counts to the gateway. This is what the code of v0.1.14 sends:

| When | What |
| --- | --- |
| A sandbox is made | whether it worked, whether it asked for a GPU, how many providers, whether it has its own policy, where its image comes from (`default`, `image`...), `kubernetes` |
| A sandbox or a policy changes | the operation, and whether it worked |
| A provider changes | the operation, whether it worked, and its kind: `github`, `openai`..., or `custom` |
| A change of a policy is approved or refused | the decision, whether it worked, and how many rules |
| A sandbox was active | how many connections, how many refused, and for which kind of reason |
| With each of them | the date, the version of OpenShell and the kind of processor |

No name, address, path, prompt, credential nor content is in it, and no number that identifies this server. NVIDIA sees the
address that calls, as any site does.

To turn it off, set `telemetryEnabled: false` in `release.yaml`, and remove the policy `telemetry` of `network.yaml`. The
variable `OPENSHELL_TELEMETRY_ENABLED` of the gateway then says `false`, and so does the one of the next sandboxes.

What the agents themselves send, to a model for example, is not in this table: it is what their policy allows.

## Before production

It only runs in development. For production:

- **Memory**: the server has no swap, and about 3.8 GB are free. Both programs ask for 96 MiB, and the sandboxes may take up to
  3 GiB: lower the quota of [`agent-sandbox`](agent-sandbox.md#the-namespace-of-the-sandboxes) first.
- List `agent-sandbox.yaml` and `openshell.yaml` in `kubernetes/environments/production/`.
- Decide what to do of the volume: today a lost disk loses the policies and the credentials.
- The agents share the kernel of the server with the application. A sandbox is a container with fewer rights, not a virtual
  machine.
- OpenShell is young: its version is 0.1, and its settings still change between two releases.

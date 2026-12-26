# step-issuer-definitions

The definitions of the issuers of step-issuer.

<!-- BEGIN component step-issuer-definitions -->

|  |  |
| --- | --- |
| Runs | step-issuer `v0.12.1` |
| Waits for | nothing |
| When its files go away | it stays in the cluster |
| Files | [`release.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer-definitions/release.yaml), [`source.yaml`](https://github.com/goabonga/vps/blob/main/kubernetes/components/step-issuer-definitions/source.yaml) |

<!-- END -->

They are apart from [step-issuer](step-issuer.md) because the cluster must know them before it
accepts an issuer. Change both versions together.

# Components of the cluster

What runs in the cluster is in `kubernetes/`. A component is a directory of
`kubernetes/components/`, and an environment lists the ones it runs in
`kubernetes/environments/<env>/kustomization.yaml`. Development runs all of them. Production runs the same
ones with other settings, but for those marked "Development only".

<!-- BEGIN components -->

| Component | What it does | Runs |
| --- | --- | --- |
| [`flux`](flux.md) | Reads the Git and OCI repositories, applies their files and installs the Helm charts. | flux-manifests `v2.10.2` |
| [`gateway-api`](gateway-api.md) | The standard definitions of the Gateway API, at the release that Cilium supports. | gateway-api `v1.6.1` |
| [`cilium`](cilium.md) | The network of the cluster, its network policies, its load balancers and its gateways. | cilium `1.20.6` |
| [`cert-manager`](cert-manager.md) | Asks for certificates, renews them and puts them in Secrets. approver-policy refuses the ones that no policy allows, trust-manager copies the authorities to trust into the namespaces. | cert-manager `v1.22.0`, cert-manager-approver-policy `v0.29.0`, trust-manager `v0.26.0` |
| [`gateway`](gateway.md) | The entrance from the Internet, at the address of the server, with its certificate. | none of its own |
| [`letsencrypt`](letsencrypt.md) | The issuers of the certificates that browsers trust. | none of its own |
| [`gateway-vpn`](gateway-vpn.md) | The entrance for the devices of the VPN, at an address of its own that nobody else reaches. | none of its own |
| [`step-ca`](step-ca.md) | The internal authority: it signs the certificates that the services prove themselves with, for 24 hours at most. | step-ca `0.31.0` |
| [`step-issuer-definitions`](step-issuer-definitions.md) | The definitions of the issuers of step-issuer. | step-issuer `v0.12.1` |
| [`step-issuer`](step-issuer.md) | The issuer `internal`: it has step-ca sign the requests of cert-manager, for each namespace its own names. | step-issuer `0.12.1` |
| [`external-dns`](external-dns.md) | Gives the pages of the VPN their names, in the DNS of the server. | external-dns `v0.24.0`, ghostunnel `v1.12.1-distroless` |
| [`redis`](redis.md) | The queue of the worker of the application. | redis `8.12.2-alpine` |
| [`cloudnative-pg`](cloudnative-pg.md) | The operator that runs PostgreSQL, limited to the namespace `postgresql`. | cloudnative-pg `0.30.0` |
| [`postgresql`](postgresql.md) | The databases of the application and of the accounts, one instance. | postgresql `18.7-minimal-trixie` |
| [`openbao`](openbao.md) | The secrets of the applications, each one read with the certificate of its application. | openbao `2.7.4` |
| [`external-secrets`](external-secrets.md) | Copies the secrets of an application from OpenBao into its namespace. | external-secrets `3.0.0` |
| [`postgresql-backup`](postgresql-backup.md) | A copy of the databases every 5 minutes, encrypted for the owner and sent to a bucket. | postgresql `18.7-minimal-trixie`, rclone `1.76.1` |
| [`openbao-backup`](openbao-backup.md) | A snapshot of OpenBao every 5 minutes, sent to a bucket. | openbao `2.7.4`, rclone `1.76.1` |
| [`monitoring`](monitoring.md) | The namespace of what measures the server and keeps its logs, closed by default. | none of its own |
| [`alertmanager`](alertmanager.md) | Sends the alerts of Prometheus to the owner by email, once the owner has given a mail server. | alertmanager `v0.35.1` |
| [`prometheus`](prometheus.md) | The measures and the alert rules, with kube-state-metrics for the state of Flux. | kube-state-metrics `v2.21.0`, prometheus `v3.17.0-distroless` |
| [`loki`](loki.md) | The logs of the cluster, kept for 14 days. | loki `3.7.11`, ghostunnel `v1.12.1-distroless` |
| [`alloy`](alloy.md) | Collects the logs and the measures of the server and of every service. | alloy `v1.23.0` |
| [`grafana`](grafana.md) | The pages that show the measures and the logs. | grafana `13.4.1`, ghostunnel `v1.12.1-distroless` |
| [`vps`](vps.md) | The namespace of the application, closed by default, whose routes may use the public gateway. | none of its own |
| [`vps-bdd`](vps-bdd.md) | The migrations of the database, which run before the api. | vps-bdd `0.1.0` |
| [`vps-api`](vps-api.md) | The api of the application, behind the public gateway. | vps-api `0.4.1` |
| [`vps-ssr`](vps-ssr.md) | The page of the application, behind the public gateway, and the server that renders it. | vps-ssr `0.3.0` |
| [`vps-run`](vps-run.md) | The worker of the application, which takes its tasks from the queue. | vps-run `0.1.0` |
| [`vps-auth`](vps-auth.md) | The accounts of the applications: an OpenID provider, public, and its console, for the devices of the VPN only. | vps-auth `0.1.1` |
| [`agent-sandbox`](agent-sandbox.md) | The definition of a sandbox for an AI agent, the controller that makes its pod and its volume, and the namespace where the sandboxes run. Development only. | agent-sandbox `v1.0.15`, agent-sandbox-controller `v1.0.15` |
| [`openshell`](openshell.md) | The gateway of OpenShell: it starts AI agents in sandboxes, and only opens to each one the network and the credentials that its policy gives. Development only. | openshell `0.1.14` |

<!-- END -->

Two versions are written for each program: a tag, for the reader, and a digest or a commit, which
is what is installed. They change together.

# Identity and certificates

Services do not use passwords between them. Each one has a certificate, and **its name is its
identity**: `<service>.<namespace>.svc`.

## Two authorities

| | Internal | Public |
| --- | --- | --- |
| Who signs | step-ca, in the cluster | Let's Encrypt |
| For | the services, between them | the browsers |
| Lasts | 24 hours, renewed 8 hours before the end | decided by Let's Encrypt |
| Trusted by | the pods, through the ConfigMap `internal-ca` | everyone |

## How a service gets its certificate

```mermaid
sequenceDiagram
  participant S as Certificate of a service
  participant C as cert-manager
  participant P as approver-policy
  participant I as step-issuer
  participant A as step-ca
  S->>C: I want redis.redis.svc
  C->>P: may the namespace redis have this name?
  P-->>C: approved
  C->>I: request
  I->>A: request, with the key of step-issuer
  A-->>C: certificate for 24 hours
  C-->>S: Secret with tls.crt, tls.key and ca.crt
```

There are two gates, since neither knows everything:

- **approver-policy** knows which namespace asks. It refuses a namespace that asks for the name of a
  service of another one.
- **step-ca** does not know the namespace, but only signs names of the cluster, in a list of
  namespaces, for 24 hours at most.

## The root stays offline

```mermaid
flowchart TB
  root["Root, 20 years<br>on the owner's computer"] --> inter["Intermediate, 2 years<br>in the cluster"]
  inter --> leaf["Certificates of the services, 24 hours"]
```

The key of the root never enters the cluster nor Git. The intermediate can only sign the names of the
cluster and of `goabonga.com`, so stealing it does not give the names of the Internet. Each
environment has its own root.

[Keys and certificates](../operations/certificates.md) tells how to make, renew and back up all this.

## Reading a new certificate

A certificate changes every 16 hours, and no pod restarts for it. Each program does it in its way:

| Program | How it uses the new one |
| --- | --- |
| Redis | its liveness probe tells it to read the files again |
| PostgreSQL | the operator sees the change of the Secret |
| OpenBao | it reads the files again by itself |
| api, page, Loki, Grafana | a ghostunnel sidecar reads them every minute |
| worker | at the next connection |

A connection that is already open stays open.

## What is not in mutual TLS

Both sides showing a certificate is the rule. The exceptions are known, and the page of each
[component](../reference/components/index.md) lists its own. They have three causes:

- the kubelet, which probes the pods, has no certificate;
- the gateway of Cilium has none to show to a service;
- some programs (Flux, Cilium, cert-manager) can only serve their measures in clear.

A network policy limits who can use most of these ways in.

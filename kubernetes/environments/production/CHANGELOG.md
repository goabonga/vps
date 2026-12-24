# Changelog

All notable changes to this component are documented here.

## [0.2.0] - 2026-12-23

### Upstream: kubernetes (v0.1.1 → v0.5.0)

- docs(kubernetes): document how a component is tested (9d162e9)
- feat(kubernetes): add the cert-manager component (cf43115)
- feat(development): run cert-manager (d8758c0)
- docs(kubernetes): document cert-manager (bdd3bb0)
- feat(kubernetes): add the gateway component (2fde131)
- feat(development): run gateway (44962f0)
- docs(kubernetes): document gateway (2493d9e)
- feat(kubernetes): add the letsencrypt component (fdfba62)
- feat(development): run letsencrypt (ee4b423)
- docs(kubernetes): document letsencrypt (55df191)
- feat(kubernetes): add step-ca, the internal authority (51c4be2)
- feat(development): run step-ca (1bd5e27)
- docs(kubernetes): document the internal authority (f85f101)
- feat(kubernetes): sign only the certificates that a policy allows (a336414)
- feat(kubernetes): add step-issuer and the issuer internal (379f933)
- feat(development): run step-issuer (159bc78)
- fix(kubernetes): let only step-issuer call step-ca (a6584d2)
- docs(kubernetes): document the certificates of the services (42139aa)
- feat(kubernetes): add redis, the queue of the worker (55eeb60)
- feat(development): run redis (cb0fc60)
- docs(kubernetes): document the queue (054cbad)
- feat(kubernetes): add the operator that runs PostgreSQL (e1f9a0c)
- feat(kubernetes): add PostgreSQL, opened by certificates only (ec1c4d5)
- feat(development): run postgresql (98a5c59)
- docs(kubernetes): document the database (4316cae)
- feat(kubernetes): add openbao, which keeps the secrets (cf10c59)
- feat(development): run openbao (01cc1e4)
- docs(kubernetes): document openbao and its keys (c8d886c)
- feat(kubernetes): add external-secrets, which copies the secrets (38856d1)
- feat(development): run external-secrets (49930f5)
- … and 30 more

## [0.1.0] - 2026-12-23

### Upstream: kubernetes (v∅ → v0.1.1)

- feat(kubernetes): describe Flux and the network of the clusters (1719f73)
- feat(release): give the kubernetes directory its own version (39dccd7)
- docs(kubernetes): document the directory (ae03eb1)
- docs(kubernetes): document the deployment of a release (aa7d3e5)
- fix(kubernetes): send no event to a controller that is not installed (b231afa)

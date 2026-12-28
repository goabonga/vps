# Changelog

All notable changes to this component are documented here.

## [0.14.0] - 2026-12-28

### Upstream: kubernetes (v0.21.0 → v0.22.0)

- feat(kubernetes): let anybody open an account in production (ae6c554)

## [0.13.0] - 2026-12-28

### Upstream: kubernetes (v0.20.0 → v0.21.0)

- feat(kubernetes): sign people in to the page in production (6abaaff)

## [0.12.0] - 2026-12-28

### Upstream: kubernetes (v0.19.0 → v0.20.0)

- feat(kubernetes): deploy the api that can ask the accounts (933d2d0)
- feat(kubernetes): deploy the ssr that can sign people in (2982916)
- feat(kubernetes): give the worker and the ssr their own keys in redis (c499081)
- feat(kubernetes): let the api and the ssr read their secrets (62439cf)
- feat(kubernetes): add the files of the sign-in of the page (3bef218)
- feat(development): sign people in to the page (af20d90)

## [0.11.0] - 2026-12-27

### Upstream: kubernetes (v0.18.1 → v0.19.0)

- feat(kubernetes): add a listener for the accounts to the public gateway (8210194)
- feat(kubernetes): publish the accounts on the internet (cb4af54)

## [0.10.1] - 2026-12-27

### Upstream: kubernetes (v0.18.0 → v0.18.1)

- fix(kubernetes): drop the lines of the port probes from the logs (efe7e93)

## [0.10.0] - 2026-12-27

### Upstream: kubernetes (v0.16.0 → v0.18.0)

- feat(kubernetes): alert when an email of the accounts takes long to leave (4403cc1)
- feat(kubernetes): keep the emails of the accounts through a restart (bfb89e3)

## [0.9.0] - 2026-12-27

### Upstream: kubernetes (v0.15.0 → v0.16.0)

- feat(kubernetes): show the accounts in the dashboard of the application (8b369dd)
- feat(kubernetes): add a dashboard for the accounts (ce65164)
- fix(kubernetes): start an older image of the accounts on newer tables (001f596)

## [0.8.0] - 2026-12-27

### Upstream: kubernetes (v0.14.0 → v0.15.0)

- feat(kubernetes): back up the database of the accounts (c5dd1b4)

## [0.7.0] - 2026-12-27

### Upstream: kubernetes (v0.13.0 → v0.14.0)

- feat(kubernetes): add a database for the accounts (45fe0df)
- feat(kubernetes): let step-ca and openbao know the accounts (ce765e6)
- feat(kubernetes): serve a public name to the vpn first (7bc4dfe)
- feat(kubernetes): add the accounts, for the vpn only (112bbe8)
- feat(kubernetes): run the accounts in production (a687169)
- feat(kubernetes): warn when the accounts are attacked or broken (de444d7)
- feat(kubernetes): declare grafana and its roles to the accounts (16a23e6)
- feat(kubernetes): let the accounts open grafana (fad0a6a)

## [0.6.0] - 2026-12-27

### Upstream: kubernetes (v0.12.0 → v0.13.0)

- fix(kubernetes): only call slow a copy, not every job (03609d9)
- feat(kubernetes): let step-ca sign the pages of the vpn (47771ae)
- feat(kubernetes): add a gateway that only answers in the vpn (2ac69b6)
- feat(kubernetes): run the gateway of the vpn in production (2e51374)
- feat(kubernetes): open grafana to the devices of the vpn (b2b7c5a)
- feat(kubernetes): keep a copy of the database on demand (a044f44)
- feat(production): copy postgresql and openbao every 5 minutes (b46fa81)
- feat(kubernetes): let step-ca sign the services of external-dns (3714c2d)
- feat(kubernetes): add external-dns for the pages of the vpn (e1065cb)
- feat(kubernetes): publish the pages of the vpn in development (cae6b9a)
- feat(kubernetes): publish the pages of the vpn in production (3fe1163)

## [0.5.0] - 2026-12-26

### Upstream: kubernetes (v0.7.0 → v0.12.0)

- docs(kubernetes): move the guides of the readme to the site (25f4fa0)
- feat(step-ca): keep the settings of a development VM in its cluster (132624d)
- feat(kubernetes): measure the dns of the cluster (a957763)
- feat(kubernetes): measure postgresql (18966f5)
- feat(kubernetes): measure how long the services take to answer (9b72d99)
- feat(kubernetes): put the dashboards of grafana in folders (f48f846)
- feat(kubernetes): show where the memory of the server goes (c10bb52)
- feat(kubernetes): show what flux left suspended (a6d959a)
- feat(kubernetes): show when each certificate is renewed (502af14)
- feat(kubernetes): count the lines of the logs in bars (49fc627)
- feat(kubernetes): show the network of the cluster in grafana (f45c39a)
- feat(kubernetes): show what is not collected in grafana (ef9e8ad)
- feat(kubernetes): show postgresql in grafana (c95443a)
- feat(kubernetes): show openbao in grafana (5da7877)
- feat(kubernetes): show the application in grafana (50fa0ef)
- feat(kubernetes): show in one page whether everything is well (2eeef5a)
- feat(kubernetes): show the containers that are close to their limit (0e4490d)
- feat(kubernetes): link the dashboards of grafana to the overview (15b3e85)
- feat(kubernetes): open grafana on the overview (35b07f0)
- feat(kubernetes): end sooner the requests that make no progress (9bcde22)
- feat(kubernetes): let a certificate read the whole database (5be4e2b)
- feat(kubernetes): let certificates take and put back snapshots of openbao (54cb85e)
- feat(kubernetes): copy the database to a bucket every 5 minutes (bd32a9a)
- feat(kubernetes): copy openbao to a bucket every 5 minutes (c6f86c6)
- feat(kubernetes): measure the scheduled jobs (8cae425)
- feat(kubernetes): measure the size of the backups (8b7ac14)
- feat(kubernetes): warn when a backup is late, slow or large (25c913e)
- feat(kubernetes): let alertmanager have secrets in openbao (825cf0c)
- feat(kubernetes): add alertmanager, which sends emails once they are set (130ce66)
- feat(development): run alertmanager (8373361)
- … and 5 more

## [0.4.0] - 2026-12-24

### Upstream: kubernetes (v0.6.2 → v0.7.0)

- feat(kubernetes): add the migrations of the database (3e9eb63)
- feat(development): run the migrations before the api (915b80a)
- feat(production): run the migrations before the api (405a79e)
- feat(kubernetes): connect the api to the database (33d1d64)
- docs(kubernetes): document the migrations (65c45f5)

## [0.3.2] - 2026-12-24

### Upstream: kubernetes (v0.6.1 → v0.6.2)

- chore: split the configuration of multicz by directory (3580bda)
- docs(kubernetes): follow the new files of multicz and the run of main (0c4b49b)
- fix(kubernetes): deploy the api whose answers keep their type (5ea21ab)
- fix(kubernetes): deploy the page whose files keep their type (d9363c1)

## [0.3.1] - 2026-12-24

### Upstream: kubernetes (v0.6.0 → v0.6.1)

- fix(kubernetes): give alloy the memory of its program (797f8df)
- fix(kubernetes): give grafana the memory of its program (7a1adb1)
- fix(kubernetes): let the database of step-ca take its memory (eaf1671)
- fix(kubernetes): give external-secrets the memory of its program (1ff29b7)
- fix(kubernetes): give more memory to the tls entrance of loki (81be732)

## [0.3.0] - 2026-12-24

### Upstream: kubernetes (v0.5.0 → v0.6.0)

- feat(production): run cert-manager (d082615)
- feat(production): run gateway (3a151e8)
- feat(production): run letsencrypt (b915129)
- feat(production): run step-ca (a6d74e9)
- feat(production): run step-issuer (768c524)
- feat(production): run redis (2195451)
- feat(production): run postgresql (28ea87f)
- feat(production): run openbao (377b85d)
- feat(production): run external-secrets (3845217)
- feat(production): run the namespace of the monitoring (6ce9f94)
- feat(production): run prometheus (ee0d3aa)
- feat(production): run loki (fd642d1)
- feat(production): run alloy (910f113)
- feat(production): run grafana (0276588)
- feat(production): run the namespace of the application (b1e2de1)
- feat(production): run the api (d45cdd2)
- feat(production): run the page (2e91a06)
- feat(production): run the worker (533d875)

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

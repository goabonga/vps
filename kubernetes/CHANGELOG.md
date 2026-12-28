# Changelog

All notable changes to this component are documented here.

## [0.23.0] - 2026-12-28

### Added

- **kubernetes**: limit sandboxes for ai agents in development (`2a8e607`)
- **kubernetes**: run openshell in development (`f8c0c01`)

## [0.22.0] - 2026-12-28

### Added

- **kubernetes**: let anybody open an account in production (`ae6c554`)

## [0.21.0] - 2026-12-28

### Added

- **kubernetes**: sign people in to the page in production (`6abaaff`)

## [0.20.0] - 2026-12-28

### Added

- **kubernetes**: deploy the api that can ask the accounts (`933d2d0`)
- **kubernetes**: deploy the ssr that can sign people in (`2982916`)
- **kubernetes**: give the worker and the ssr their own keys in redis (`c499081`)
- **kubernetes**: let the api and the ssr read their secrets (`62439cf`)
- **kubernetes**: add the files of the sign-in of the page (`3bef218`)
- **development**: sign people in to the page (`af20d90`)

## [0.19.0] - 2026-12-27

### Added

- **kubernetes**: add a listener for the accounts to the public gateway (`8210194`)
- **kubernetes**: publish the accounts on the internet (`cb4af54`)

## [0.18.1] - 2026-12-27

### Fixed

- **kubernetes**: drop the lines of the port probes from the logs (`efe7e93`)

## [0.18.0] - 2026-12-27

### Added

- **kubernetes**: keep the emails of the accounts through a restart (`bfb89e3`)

## [0.17.0] - 2026-12-27

### Added

- **kubernetes**: alert when an email of the accounts takes long to leave (`4403cc1`)

## [0.16.0] - 2026-12-27

### Added

- **kubernetes**: show the accounts in the dashboard of the application (`8b369dd`)
- **kubernetes**: add a dashboard for the accounts (`ce65164`)

### Fixed

- **kubernetes**: start an older image of the accounts on newer tables (`001f596`)

## [0.15.0] - 2026-12-27

### Added

- **kubernetes**: back up the database of the accounts (`c5dd1b4`)

## [0.14.0] - 2026-12-27

### Added

- **kubernetes**: add a database for the accounts (`45fe0df`)
- **kubernetes**: let step-ca and openbao know the accounts (`ce765e6`)
- **kubernetes**: serve a public name to the vpn first (`7bc4dfe`)
- **kubernetes**: add the accounts, for the vpn only (`112bbe8`)
- **kubernetes**: run the accounts in production (`a687169`)
- **kubernetes**: warn when the accounts are attacked or broken (`de444d7`)
- **kubernetes**: declare grafana and its roles to the accounts (`16a23e6`)
- **kubernetes**: let the accounts open grafana (`fad0a6a`)

## [0.13.0] - 2026-12-26

### Added

- **kubernetes**: let step-ca sign the pages of the vpn (`47771ae`)
- **kubernetes**: add a gateway that only answers in the vpn (`2ac69b6`)
- **kubernetes**: run the gateway of the vpn in production (`2e51374`)
- **kubernetes**: open grafana to the devices of the vpn (`b2b7c5a`)
- **kubernetes**: keep a copy of the database on demand (`a044f44`)
- **production**: copy postgresql and openbao every 5 minutes (`b46fa81`)
- **kubernetes**: let step-ca sign the services of external-dns (`3714c2d`)
- **kubernetes**: add external-dns for the pages of the vpn (`e1065cb`)
- **kubernetes**: publish the pages of the vpn in development (`cae6b9a`)
- **kubernetes**: publish the pages of the vpn in production (`3fe1163`)

## [0.12.1] - 2026-12-26

### Fixed

- **kubernetes**: only call slow a copy, not every job (`03609d9`)

## [0.12.0] - 2026-12-25

### Added

- **kubernetes**: let alertmanager have secrets in openbao (`825cf0c`)
- **kubernetes**: add alertmanager, which sends emails once they are set (`130ce66`)
- **development**: run alertmanager (`8373361`)
- **production**: run alertmanager (`d8aec55`)
- **kubernetes**: send the alerts of prometheus to alertmanager (`4311f02`)
- **kubernetes**: measure what is not sent (`95ea264`)
- **kubernetes**: warn when the alerts are not sent (`1696ab2`)
- **kubernetes**: link each alert to its runbook (`7ee57ab`)

## [0.11.0] - 2026-12-25

### Added

- **kubernetes**: let a certificate read the whole database (`5be4e2b`)
- **kubernetes**: let certificates take and put back snapshots of openbao (`54cb85e`)
- **kubernetes**: copy the database to a bucket every 5 minutes (`bd32a9a`)
- **kubernetes**: copy openbao to a bucket every 5 minutes (`c6f86c6`)
- **kubernetes**: measure the scheduled jobs (`8cae425`)
- **kubernetes**: measure the size of the backups (`8b7ac14`)
- **kubernetes**: warn when a backup is late, slow or large (`25c913e`)

## [0.10.0] - 2026-12-25

### Added

- **kubernetes**: end sooner the requests that make no progress (`9bcde22`)

## [0.9.0] - 2026-12-25

### Added

- **kubernetes**: measure the dns of the cluster (`a957763`)
- **kubernetes**: measure postgresql (`18966f5`)
- **kubernetes**: measure how long the services take to answer (`9b72d99`)
- **kubernetes**: put the dashboards of grafana in folders (`f48f846`)
- **kubernetes**: show where the memory of the server goes (`c10bb52`)
- **kubernetes**: show what flux left suspended (`a6d959a`)
- **kubernetes**: show when each certificate is renewed (`502af14`)
- **kubernetes**: count the lines of the logs in bars (`49fc627`)
- **kubernetes**: show the network of the cluster in grafana (`f45c39a`)
- **kubernetes**: show what is not collected in grafana (`ef9e8ad`)
- **kubernetes**: show postgresql in grafana (`c95443a`)
- **kubernetes**: show openbao in grafana (`5da7877`)
- **kubernetes**: show the application in grafana (`50fa0ef`)
- **kubernetes**: show in one page whether everything is well (`2eeef5a`)
- **kubernetes**: show the containers that are close to their limit (`0e4490d`)
- **kubernetes**: link the dashboards of grafana to the overview (`15b3e85`)
- **kubernetes**: open grafana on the overview (`35b07f0`)

## [0.8.0] - 2026-12-25

### Added

- **step-ca**: keep the settings of a development VM in its cluster (`132624d`)

## [0.7.0] - 2026-12-24

### Added

- **kubernetes**: add the migrations of the database (`3e9eb63`)
- **development**: run the migrations before the api (`915b80a`)
- **production**: run the migrations before the api (`405a79e`)
- **kubernetes**: connect the api to the database (`33d1d64`)

## [0.6.2] - 2026-12-24

### Fixed

- **kubernetes**: deploy the api whose answers keep their type (`5ea21ab`)
- **kubernetes**: deploy the page whose files keep their type (`d9363c1`)

## [0.6.1] - 2026-12-24

### Fixed

- **kubernetes**: give alloy the memory of its program (`797f8df`)
- **kubernetes**: give grafana the memory of its program (`7a1adb1`)
- **kubernetes**: let the database of step-ca take its memory (`eaf1671`)
- **kubernetes**: give external-secrets the memory of its program (`1ff29b7`)
- **kubernetes**: give more memory to the tls entrance of loki (`81be732`)

## [0.6.0] - 2026-12-24

### Added

- **production**: run cert-manager (`d082615`)
- **production**: run gateway (`3a151e8`)
- **production**: run letsencrypt (`b915129`)
- **production**: run step-ca (`a6d74e9`)
- **production**: run step-issuer (`768c524`)
- **production**: run redis (`2195451`)
- **production**: run postgresql (`28ea87f`)
- **production**: run openbao (`377b85d`)
- **production**: run external-secrets (`3845217`)
- **production**: run the namespace of the monitoring (`6ce9f94`)
- **production**: run prometheus (`ee0d3aa`)
- **production**: run loki (`fd642d1`)
- **production**: run alloy (`910f113`)
- **production**: run grafana (`0276588`)
- **production**: run the namespace of the application (`b1e2de1`)
- **production**: run the api (`d45cdd2`)
- **production**: run the page (`2e91a06`)
- **production**: run the worker (`533d875`)

## [0.5.0] - 2026-12-23

### Added

- **kubernetes**: add openbao, which keeps the secrets (`cf10c59`)
- **development**: run openbao (`01cc1e4`)
- **kubernetes**: add external-secrets, which copies the secrets (`38856d1`)
- **development**: run external-secrets (`49930f5`)
- **kubernetes**: add the namespace of the monitoring (`ec1b147`)
- **development**: run the namespace of the monitoring (`20bf6bf`)
- **kubernetes**: add prometheus and the rules of its alerts (`b0917c0`)
- **development**: run prometheus (`393be33`)
- **kubernetes**: add loki, which keeps the logs (`8e8122a`)
- **development**: run loki (`62d5238`)
- **kubernetes**: serve the measures of the cilium agent (`5a91006`)
- **kubernetes**: add alloy, which collects the logs and the measures (`a5cfcd3`)
- **development**: run alloy (`e58c893`)
- **kubernetes**: add grafana and its dashboards (`8ca9646`)
- **development**: run grafana (`5e500f0`)
- **kubernetes**: add the namespace of the application (`829d826`)
- **development**: run the namespace of the application (`7ec859d`)
- **kubernetes**: add the api behind the public gateway (`9bad426`)
- **development**: give the gateway the name of the api (`6ad8896`)
- **development**: run the api (`e7a57d6`)
- **kubernetes**: add the page behind the public gateway (`a915c3c`)
- **development**: give the gateway the second name of the page (`0df1d23`)
- **development**: run the page (`ff587fe`)
- **kubernetes**: add the worker (`a6319d9`)
- **development**: run the worker (`4cbd3b7`)

## [0.4.0] - 2026-12-23

### Added

- **kubernetes**: add redis, the queue of the worker (`55eeb60`)
- **development**: run redis (`cb0fc60`)
- **kubernetes**: add the operator that runs PostgreSQL (`e1f9a0c`)
- **kubernetes**: add PostgreSQL, opened by certificates only (`ec1c4d5`)
- **development**: run postgresql (`98a5c59`)

## [0.3.0] - 2026-12-23

### Added

- **kubernetes**: add step-ca, the internal authority (`51c4be2`)
- **development**: run step-ca (`1bd5e27`)
- **kubernetes**: sign only the certificates that a policy allows (`a336414`)
- **kubernetes**: add step-issuer and the issuer internal (`379f933`)
- **development**: run step-issuer (`159bc78`)

### Fixed

- **kubernetes**: let only step-issuer call step-ca (`a6584d2`)

## [0.2.0] - 2026-12-23

### Added

- **kubernetes**: add the cert-manager component (`cf43115`)
- **development**: run cert-manager (`d8758c0`)
- **kubernetes**: add the gateway component (`2fde131`)
- **development**: run gateway (`44962f0`)
- **kubernetes**: add the letsencrypt component (`fdfba62`)
- **development**: run letsencrypt (`ee4b423`)

## [0.1.1] - 2026-12-23

### Fixed

- **kubernetes**: send no event to a controller that is not installed (`b231afa`)

## [0.1.0] - 2026-12-23

### Added

- **kubernetes**: describe Flux and the network of the clusters (`1719f73`)
- **release**: give the kubernetes directory its own version (`39dccd7`)

# Changelog

All notable changes to this component are documented here.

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

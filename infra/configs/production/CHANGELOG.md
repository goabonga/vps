# Changelog

## [0.5.0] - 2026-12-27

### Added

- **production**: keep the states of hf-models in the bucket (`50fb21d`)

### Upstream: infra (v0.3.0 → v0.4.0)

- docs(infra): follow the new files of multicz and the run of main (38bfac6)
- docs(infra): move the guides of the readme to the site (7ad7e12)
- feat(bootstrap): copy the credentials to the repository of their access (d22351a)

## [0.4.0] - 2026-12-26

### Added

- **production**: describe the storage of the backups (`f74018c`)

## [0.3.1] - 2026-12-22

### Upstream: infra (v0.2.1 → v0.3.0)

- docs(terragrunt): document an unreadable reviewed plan (d142799)
- fix(bootstrap): accept changed backend settings in a remote run (af07702)
- feat(bootstrap): lock the state of the bootstrap during a run (79c3799)
- feat(infra): lock the state of the units during a run (e9879ac)
- docs(infra): document the lock of the states (fdfd24b)

## [0.3.0] - 2026-12-22

### Added

- **production**: let the ansible apply read its stored plans (`ebfa27b`)

### Upstream: infra (v0.2.0 → v0.2.1)

- ci(terragrunt): store a digest of the planned changes (f021780)
- docs(terragrunt): document the comparison of the plans (0318514)
- fix(bootstrap): let the access token win over the credentials of .env (120be56)
- fix(infra): load only the access token when there is one (a2e2a70)
- docs(infra): document the access token and the ansible apply access (b14d9bb)
- chore: upgrade the ovh provider of the bootstrap to 2.27.0 (7dbfcb1)

## [0.2.0] - 2026-12-22

### Added

- **production**: give each pipeline its own access (`054ff1a`)

### Upstream: infra (v0.1.0 → v0.2.0)

- docs(github): document the environments defined as files (b07a83a)
- docs(github): mention the approval of the applies (3906cb0)
- docs(infra): correct who creates the state bucket (0a3087a)
- feat(bootstrap): copy the pipeline credentials to github (65cc001)
- docs(infra): document the credentials of the pipelines (38309fa)

## [0.1.1] - 2026-12-22

_No notable changes._

## [0.1.0] - 2026-11-03

### Added

- **production**: configure the production infrastructure (`bc1a2b6`)
- **production**: keep the stored plans for seven days (`e53a3db`)

### Upstream: infra (v∅ → v0.1.0)

- feat(infra): add the terragrunt root and the vps unit (46d6a42)
- docs(infra): describe the layout of the infra directory (e296e1f)
- feat(bootstrap): add the state storage unit and its script (524c8b8)
- chore(infra): add a makefile running the module checks (330cba5)
- chore(infra): add make targets generating the module docs (07ff644)
- docs(infra): document the infra directory (e665e93)
- docs(infra): document the retention of the stored plans (672643d)

### Upstream: module-vps (v∅ → v0.1.0)

- feat(vps): add the vps module (8995895)
- test(vps): test the vps module offline (4131ea9)
- docs(vps): document the vps module (1fd728b)

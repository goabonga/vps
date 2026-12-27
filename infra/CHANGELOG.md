# Changelog

## [0.4.0] - 2026-12-27

### Added

- **bootstrap**: copy the credentials to the repository of their access (`d22351a`)

## [0.3.0] - 2026-12-22

### Added

- **bootstrap**: lock the state of the bootstrap during a run (`79c3799`)
- **infra**: lock the state of the units during a run (`e9879ac`)

### Fixed

- **bootstrap**: accept changed backend settings in a remote run (`af07702`)

## [0.2.1] - 2026-12-22

### Fixed

- **bootstrap**: let the access token win over the credentials of .env (`120be56`)
- **infra**: load only the access token when there is one (`a2e2a70`)

## [0.2.0] - 2026-12-22

### Added

- **bootstrap**: copy the pipeline credentials to github (`65cc001`)

## [0.1.0] - 2026-11-03

### Added

- **infra**: add the terragrunt root and the vps unit (`46d6a42`)
- **bootstrap**: add the state storage unit and its script (`524c8b8`)

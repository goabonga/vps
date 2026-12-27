# Changelog

## [0.11.0] - 2026-12-27

### Added

- **openvpn**: make profiles for computers with their own dnsmasq (`f51824c`)

### Fixed

- **firewall**: ignore the number of addresses that the limit follows (`08aaa0a`)

## [0.10.0] - 2026-12-26

### Added

- **openvpn**: give dns names to the devices (`a49dc16`)
- **openvpn**: tell the devices which dns server to ask (`f8a6147`)
- **dns**: add role answering the devices of the vpn (`ab2f9b2`)
- **dns**: apply role in the site playbook (`9e62326`)
- **dns**: let external-dns publish the names of a domain (`3a13d48`)

## [0.9.0] - 2026-12-25

### Added

- **firewall**: limit the new connections of one address (`6516a4c`)

## [0.8.1] - 2026-12-24

### Fixed

- **k3s**: fetch the images of the cluster over ipv4 (`c5e1f53`)

## [0.8.0] - 2026-12-23

### Added

- **kubernetes**: describe Flux and the network of the clusters (`1719f73`)
- **cilium**: install what the kubernetes directory describes (`61ef538`)
- **flux**: install it once and leave its upgrades to Flux (`bbd08ee`)

## [0.7.0] - 2026-12-23

### Added

- **flux**: add role applying what a repository describes (`5533dc7`)
- **flux**: apply role in the site playbook (`8bc7452`)

## [0.6.0] - 2026-12-23

### Added

- **cilium**: add role giving the cluster its network (`85a3f15`)
- **cilium**: apply role in the site playbook (`74ab0b2`)

## [0.5.0] - 2026-12-23

### Added

- **k3s**: add role running a cluster of one node (`4bec2ff`)
- **k3s**: apply role in the site playbook (`4ba51da`)

## [0.4.0] - 2026-12-22

### Added

- **firewall**: add role closing the ports of the host (`3989470`)
- **firewall**: apply role in the site playbook (`96ff4b8`)

## [0.3.1] - 2026-12-22

### Fixed

- **openvpn**: do without the acceleration of the kernel (`5f40ad0`)

## [0.3.0] - 2026-12-22

### Added

- **openvpn**: add role running a VPN managed over SSH (`f06afd6`)
- **openvpn**: apply role in the site playbook (`bc92c4e`)

## [0.2.0] - 2026-12-22

### Added

- **ssh**: add role managing the settings of the SSH server (`4be2c45`)
- **ssh**: apply role in the site playbook (`c090bc1`)

## [0.1.0] - 2026-11-03

### Added

- **collection**: add galaxy collection metadata for goabonga.vps (`f283c1f`)
- **version**: add role displaying the deployment version (`9564f9b`)
- **version**: apply role in the site playbook (`7ac78b6`)
- **sysctl**: add role skeleton (`6dd006b`)
- **sysctl**: validate parameters (`5eaf9ef`)
- **sysctl**: persist parameters in a sysctl.d file (`5b41be7`)
- **sysctl**: apply parameters at runtime (`62794d7`)
- **sysctl**: verify running values and detect drift (`27e6211`)
- **sysctl**: add strict mode (`0461970`)
- **sysctl**: support check and diff modes (`9a57d95`)
- **sysctl**: restore previous values when the application fails (`767e228`)
- **sysctl**: add profiles with the security profile (`56fd48d`)
- **sysctl**: add the network profile (`c3a2c72`)
- **sysctl**: add the memory profile (`7b0aa62`)
- **sysctl**: add the filesystem profile (`7adb005`)
- **sysctl**: apply role in the site playbook (`2eed142`)

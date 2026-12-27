# Changelog

All notable changes to this component are documented here.

## [0.9.1] - 2026-12-27

### Upstream: collection (v0.10.0 → v0.11.0)

- fix(firewall): ignore the number of addresses that the limit follows (08aaa0a)
- feat(openvpn): make profiles for computers with their own dnsmasq (f51824c)

## [0.9.0] - 2026-12-27

### Added

- **production**: name the devices of the vpn and answer them (`f4b92b6`)
- **production**: let the cluster publish names for the vpn (`246fcbe`)

### Upstream: collection (v0.9.0 → v0.10.0)

- feat(openvpn): give dns names to the devices (a49dc16)
- feat(openvpn): tell the devices which dns server to ask (f8a6147)
- feat(dns): add role answering the devices of the vpn (ab2f9b2)
- feat(dns): apply role in the site playbook (9e62326)
- feat(dns): let external-dns publish the names of a domain (3a13d48)

## [0.8.0] - 2026-12-26

### Added

- **production**: limit the callers of the web (`d905c33`)

### Upstream: collection (v0.8.1 → v0.9.0)

- chore: say where the updates of k3s are published (60dc0c8)
- chore: say where the updates of helm are published (03022ff)
- feat(firewall): limit the new connections of one address (6516a4c)

## [0.7.1] - 2026-12-24

### Upstream: collection (v0.8.0 → v0.8.1)

- refactor(collection): list what the archive holds (6de1296)
- fix(k3s): fetch the images of the cluster over ipv4 (c5e1f53)

## [0.7.0] - 2026-12-23

### Added

- **production**: make Flux follow the deployed releases (`5385cf9`)

## [0.6.0] - 2026-12-23

### Added

- **cilium**: install what the kubernetes directory describes (`61ef538`)
- **flux**: install it once and leave its upgrades to Flux (`bbd08ee`)

### Upstream: collection (v0.7.0 → v0.8.0)

- feat(kubernetes): describe Flux and the network of the clusters (1719f73)
- feat(cilium): install what the kubernetes directory describes (61ef538)
- feat(flux): install it once and leave its upgrades to Flux (bbd08ee)

## [0.5.0] - 2026-12-23

### Added

- **production**: configure the flux role (`422f4ed`)

### Upstream: collection (v0.6.0 → v0.7.0)

- feat(flux): add role applying what a repository describes (5533dc7)
- feat(flux): apply role in the site playbook (8bc7452)

## [0.4.0] - 2026-12-23

### Added

- **production**: configure the k3s role (`8f4bd50`)
- **production**: open the firewall to the web and the containers (`3482364`)
- **production**: set the kernel parameter that Cilium locks (`45ec8e7`)
- **production**: configure the cilium role (`af492b5`)

### Upstream: collection (v0.4.0 → v0.6.0)

- feat(k3s): add role running a cluster of one node (4bec2ff)
- feat(k3s): apply role in the site playbook (4ba51da)
- feat(cilium): add role giving the cluster its network (85a3f15)
- feat(cilium): apply role in the site playbook (74ab0b2)

## [0.3.0] - 2026-12-22

### Added

- **production**: configure the firewall role (`9480e70`)

### Upstream: collection (v0.3.1 → v0.4.0)

- feat(firewall): add role closing the ports of the host (3989470)
- feat(firewall): apply role in the site playbook (96ff4b8)

## [0.2.1] - 2026-12-22

### Upstream: collection (v0.3.0 → v0.3.1)

- fix(openvpn): do without the acceleration of the kernel (5f40ad0)

## [0.2.0] - 2026-12-22

### Added

- **production**: configure the ssh role (`2917c68`)
- **production**: configure the openvpn role (`a3d8697`)

### Upstream: collection (v0.2.0 → v0.3.0)

- feat(openvpn): add role running a VPN managed over SSH (f06afd6)
- feat(openvpn): apply role in the site playbook (bc92c4e)

## [0.1.1] - 2026-12-22

### Upstream: collection (v0.1.0 → v0.2.0)

- test(sysctl): run the role case by case on a real kernel (82c482e)
- feat(ssh): add role managing the settings of the SSH server (4be2c45)
- feat(ssh): apply role in the site playbook (c090bc1)

## [0.1.0] - 2026-11-03

### Added

- **production**: add production inventory (`2f9c038`)
- **production**: pin the collection used by the production deployment (`e398894`)
- **production**: configure the sysctl role (`8a629f3`)

### Upstream: collection (v∅ → v0.1.0)

- feat(collection): add galaxy collection metadata for goabonga.vps (f283c1f)
- build: leave the local development state out of the collection (1eb8dbb)
- chore: add multicz config for the collection (2d3e39a)
- feat(version): add role displaying the deployment version (9564f9b)
- feat(version): apply role in the site playbook (7ac78b6)
- chore: add collection install script (e20fc98)
- feat(sysctl): add role skeleton (6dd006b)
- feat(sysctl): validate parameters (5eaf9ef)
- feat(sysctl): persist parameters in a sysctl.d file (5b41be7)
- feat(sysctl): apply parameters at runtime (62794d7)
- feat(sysctl): verify running values and detect drift (27e6211)
- feat(sysctl): add strict mode (0461970)
- feat(sysctl): support check and diff modes (9a57d95)
- feat(sysctl): restore previous values when the application fails (767e228)
- feat(sysctl): add profiles with the security profile (56fd48d)
- feat(sysctl): add the network profile (c3a2c72)
- feat(sysctl): add the memory profile (7b0aa62)
- feat(sysctl): add the filesystem profile (7adb005)
- feat(sysctl): apply role in the site playbook (2eed142)
- build(collection): leave the infra directory out of the collection (01766fa)

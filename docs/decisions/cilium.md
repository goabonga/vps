# Cilium for the network and the entrance

## Context

The cluster needs a network, policies between the services, a load balancer without a cloud, and a public
entrance. The history does not compare Cilium with other programs.

## Choice

Cilium does the four, with the Gateway API for the entrance. Ansible installs it once and never
changes it, so that Flux can upgrade it.

## Consequences

- One program to upgrade for the four needs.
- The firewall of the host must trust the interfaces of the containers.
- The kernel setting `unprivileged_bpf_disabled` is 1 and not 2: Cilium sets it, and only a
  reboot can undo it.
- Its gateway cannot show a certificate to the services.

Pull requests: [#52](https://github.com/goabonga/vps/pull/52).

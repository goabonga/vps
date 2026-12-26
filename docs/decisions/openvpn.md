# OpenVPN, with devices outside of the inventory

## Context

The API of the cluster is closed to the Internet, and the owner needs a way in.

## Choice

An OpenVPN server, whose devices are managed on the host by a small menu over SSH. The keys are
made there and never leave it, but in the profile of a device. The history does not say why
OpenVPN was preferred to another VPN.

## Consequences

- Adding or removing a device needs no commit nor deployment, and cuts nobody else.
- The list of the devices is only on the server: it must be copied by hand.
- The acceleration of the kernel is off, since the traffic would go around Cilium. It costs more
  processor.

Pull requests: [#41](https://github.com/goabonga/vps/pull/41), [#44](https://github.com/goabonga/vps/pull/44).

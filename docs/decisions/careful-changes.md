# A change that can lock out undoes itself

## Context

Ansible works through SSH. A bad setting of SSH or of the firewall closes the door that would be
needed to repair it.

## Choice

Before the change, the host itself plans the return to the previous settings. Ansible then opens
a new connection, and only cancels the return when it works.

## Consequences

- A mistake costs two minutes, not a rescue mode.
- The rules of the firewall are kept for the next boot only after this new connection.
- Some settings of SSH are refused by the role, since it could not check them this way.

Pull requests: [#36](https://github.com/goabonga/vps/pull/36), [#45](https://github.com/goabonga/vps/pull/45).

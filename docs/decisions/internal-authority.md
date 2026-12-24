# step-ca for the services, beside OpenBao

## Context

The services prove to each other who they are. OpenBao, which keeps the secrets, is one of them:
it only answers to a certificate, so the authority must exist before it. The history does not
compare step-ca with the authority that OpenBao could also be.

## Choice

step-ca is the authority, with an offline root for each environment. cert-manager asks,
approver-policy decides, step-issuer carries. OpenBao only keeps secrets. The chart of step-ca
is not used, since it makes the key of the root in the cluster.

## Consequences

- The names are the identities: no password between the services.
- The owner makes the keys once per environment, from a computer, before the cluster can run.
- Each program must read its certificate again every 16 hours, and the tests check that no pod
  restarts for it.
- The intermediate must be renewed by hand every two years.

Pull requests: [#73](https://github.com/goabonga/vps/pull/73), [#76](https://github.com/goabonga/vps/pull/76).

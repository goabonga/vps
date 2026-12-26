# ghostunnel in front of what cannot check a certificate

## Context

Some programs, such as Loki, the api and the ssr, cannot check the name in the certificate of a
caller.

## Choice

A small ghostunnel sidecar serves their port in TLS, checks who calls, and reads a renewed
certificate every minute. The program itself only listens inside its pod. The worker needs none:
it only calls Redis, and its library can show a certificate.

## Consequences

- The programs know nothing about certificates.
- One more container for each of them, with its own port for the probes.
- For the public gateway, which has no certificate to show, the sidecar asks for none, and the
  network policy decides who calls.

Pull requests: [#74](https://github.com/goabonga/vps/pull/74), [#77](https://github.com/goabonga/vps/pull/77).

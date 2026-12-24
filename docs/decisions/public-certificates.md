# Let's Encrypt through the port 80

## Context

The public names need certificates that browsers trust, and that renew themselves.

## Choice

Let's Encrypt checks the names with a page on the port 80 (HTTP-01), so the cluster needs no
access to the DNS provider.

## Consequences

- The records are made once by hand, and must all lead to the server before the certificate
  comes.
- The port 80 stays open.
- The tests use Pebble: the real Let's Encrypt was first used in production.

Pull requests: [#72](https://github.com/goabonga/vps/pull/72).

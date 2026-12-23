#!/bin/sh
# Says whether Redis answers. With "reload", makes it read its certificate again first: Redis
# only does so when it is told to, and a renewed certificate changes the files alone. The
# connections that are open stay open.
set -u

call() {
  redis-cli -h redis.redis.svc --tls --cacert /tls/ca.crt --cert /tls/tls.crt --key /tls/tls.key "$@" 2>&1
}

if [ "$*" = reload ]; then
  answer=$(call CONFIG SET tls-cert-file /tls/tls.crt tls-key-file /tls/tls.key tls-ca-cert-file /tls/ca.crt)
  # Redis keeps the certificate it had: said in its log, and not a reason to restart it.
  [ "$answer" = OK ] || echo "the certificate was not read again: $answer" > /proc/1/fd/1
fi
[ "$(call PING)" = PONG ]

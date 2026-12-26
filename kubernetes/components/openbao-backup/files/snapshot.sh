#!/bin/sh
# Takes a snapshot of OpenBao with the certificate of the pod. OpenBao encrypts what it stores:
# only seal.key, that the owner keeps, reads it. The command checks what it received.
set -eu

BAO_TOKEN=$(bao login -method=cert -token-only name=snapshot)
export BAO_TOKEN

name=$(date -u +%Y-%m-%dT%H%M%SZ).snap
recent=/work/copy/$BUCKET-recent/openbao
mkdir -p "$recent"
bao operator raft snapshot save "$recent/$name"
bao token revoke -self > /dev/null
test -s "$recent/$name"

# The first ones after 03:00 are kept for longer: three, in case one fails.
case $(date -u +%H%M) in
  030? | 031[0-4])
    mkdir -p "/work/copy/$BUCKET-daily/openbao"
    ln "$recent/$name" "/work/copy/$BUCKET-daily/openbao/$name"
    ;;
esac
# Alloy reads the size in this line.
echo "copied bytes=$(stat -c %s "$recent/$name")"

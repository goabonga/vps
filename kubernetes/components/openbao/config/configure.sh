#!/bin/sh
# Gives each application of the file "applications" its policy, and takes back the others.
# OpenBao is called with the certificate of the pod (see server.hcl).
set -eu

CONFIG=${CONFIG:-/config}

BAO_TOKEN=$(bao login -method=cert -token-only name=admin)
export BAO_TOKEN

bao policy write admin "$CONFIG/admin.hcl"
if ! bao secrets list -format=json | grep -q '"kv/"'; then
  bao secrets enable -path=kv -version=2 kv
fi

# What takes the snapshots, which are encrypted, may do nothing else.
bao policy write snapshot "$CONFIG/snapshot.hcl"
bao write auth/cert/certs/snapshot certificate="@$BAO_CACERT" allowed_dns_sans=backup.openbao.svc \
  token_policies=snapshot token_ttl=5m token_max_ttl=5m

wanted=" admin snapshot "
for application in $(grep -v '^#' "$CONFIG/applications"); do
  namespace=${application%/*}
  service=${application#*/}
  name="$service.$namespace"
  wanted="$wanted$name "
  bao policy write "$name" - << POLICY
path "kv/data/$namespace/$service/*" {
  capabilities = ["read"]
}
POLICY
  bao write "auth/cert/certs/$name" certificate="@$BAO_CACERT" allowed_dns_sans="$name.svc" \
    token_policies="$name" token_ttl=10m token_max_ttl=1h
done

for role in $(bao list auth/cert/certs | tail -n +3); do
  case "$wanted" in *" $role "*) ;; *) bao delete "auth/cert/certs/$role" ;; esac
done
for policy in $(bao policy list); do
  case "$wanted default root " in *" $policy "*) ;; *) bao policy delete "$policy" ;; esac
done

bao token revoke -self

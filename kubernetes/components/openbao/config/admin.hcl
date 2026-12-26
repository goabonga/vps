# What the pod of OpenBao may do: apply applications, and what scripts/openbao.py asks for.

path "sys/policies/acl" {
  capabilities = ["list"]
}

path "sys/policies/acl/*" {
  capabilities = ["create", "read", "update", "delete"]
}

path "auth/cert/certs" {
  capabilities = ["list"]
}

path "auth/cert/certs/*" {
  capabilities = ["create", "read", "update", "delete"]
}

path "sys/mounts" {
  capabilities = ["read"]
}

path "sys/mounts/kv" {
  capabilities = ["create", "update"]
}

# It writes secrets, and does not read them.
path "kv/data/*" {
  capabilities = ["create", "update"]
}

path "kv/metadata/*" {
  capabilities = ["read", "list", "delete"]
}

# Puts a snapshot back in a new OpenBao.
path "sys/storage/raft/snapshot-force" {
  capabilities = ["create", "update"]
}

path "sys/rotate/recovery/init" {
  capabilities = ["create", "read", "update", "sudo"]
}

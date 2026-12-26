# What the backup of OpenBao may do: read the whole storage, as OpenBao encrypts it.

path "sys/storage/raft/snapshot" {
  capabilities = ["read"]
}

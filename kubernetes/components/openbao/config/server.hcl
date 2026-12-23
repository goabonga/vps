# The server, and what it does once, the first time it starts.

storage "raft" {
  path    = "/data"
  node_id = "openbao-0"
}

api_addr     = "https://openbao.openbao.svc:8200"
cluster_addr = "https://127.0.0.1:8201"

listener "tcp" {
  address         = "0.0.0.0:8200"
  cluster_address = "127.0.0.1:8201"

  # Nobody gets an answer without a certificate of the internal authority.
  tls_cert_file                      = "/tls/tls.crt"
  tls_key_file                       = "/tls/tls.key"
  tls_client_ca_file                 = "/tls/ca.crt"
  tls_require_and_verify_client_cert = true
  tls_min_version                    = "tls13"
  # cert-manager renews the files.
  tls_auto_reload = true

  # A certificate is enough to read the metrics: they hold no secret.
  telemetry {
    unauthenticated_metrics_access = true
  }
}

telemetry {
  disable_hostname          = true
  prometheus_retention_time = "2m"
}

# Unlocks OpenBao when it starts, with the key that scripts/openbao.py made.
seal "static" {
  current_key_id = "1"
  current_key    = "file:///seal/1"
}

# Who asked for what, with the values hashed. The kubelet limits the size of these logs.
audit "file" "stdout" {
  description = "Standard output"
  options {
    file_path = "stdout"
  }
}

# The first start gives no root token. The pod gets the rights of admin.hcl from its own
# certificate, then configure.sh does the rest.
initialize "admin" {
  request "policy" {
    operation = "update"
    path      = "sys/policies/acl/admin"
    data = {
      policy = {
        eval_source = "file"
        eval_type   = "string"
        path        = "/config/admin.hcl"
      }
    }
  }

  request "certificates" {
    operation = "update"
    path      = "sys/auth/cert"
    data = {
      type = "cert"
    }
  }

  request "role" {
    operation = "update"
    path      = "auth/cert/certs/admin"
    data = {
      certificate = {
        eval_source = "file"
        eval_type   = "string"
        path        = "/tls/ca.crt"
      }
      allowed_dns_sans = "openbao.openbao.svc"
      token_policies   = "admin"
      token_ttl        = "5m"
      token_max_ttl    = "5m"
    }
  }
}

output "project_id" {
  description = "Id of the Public Cloud project."
  value       = local.project_id
}

output "user_id" {
  description = "Id of the user that accesses the bucket."
  value       = ovh_cloud_project_user.this.id
}

output "access_key_id" {
  description = "S3 access key id (AWS_ACCESS_KEY_ID)."
  value       = ovh_cloud_project_user_s3_credential.this.access_key_id
}

output "secret_access_key" {
  description = "S3 secret access key (AWS_SECRET_ACCESS_KEY)."
  value       = ovh_cloud_project_user_s3_credential.this.secret_access_key
  sensitive   = true
}

output "bucket_name" {
  description = "Name of the state bucket."
  value       = ovh_cloud_storage_object_bucket.this.name
}

output "oauth2_client_id" {
  description = "Client id of the OAuth2 service account (OVH_CLIENT_ID); null when none."
  value       = one(ovh_me_api_oauth2_client.this[*].client_id)
}

output "oauth2_client_secret" {
  description = "Client secret of the OAuth2 service account (OVH_CLIENT_SECRET); null when none."
  value       = one(ovh_me_api_oauth2_client.this[*].client_secret)
  sensitive   = true
}

output "ci_credentials" {
  description = "Secrets of each GitHub environment of ci_access, by name (AWS_*, and OVH_CLIENT_* when it has an OAuth2 service account)."
  value = {
    for name, access in var.ci_access : name => merge(
      {
        AWS_ACCESS_KEY_ID     = ovh_cloud_project_user_s3_credential.ci[name].access_key_id
        AWS_SECRET_ACCESS_KEY = ovh_cloud_project_user_s3_credential.ci[name].secret_access_key
      },
      length(access.iam_policies) == 0 ? {} : {
        OVH_CLIENT_ID     = ovh_me_api_oauth2_client.ci[name].client_id
        OVH_CLIENT_SECRET = ovh_me_api_oauth2_client.ci[name].client_secret
      },
    )
  }
  sensitive = true
}

output "ci_repositories" {
  description = "GitHub repository of the environments of ci_access that are not in the one of this configuration, by name."
  value       = { for name, access in var.ci_access : name => access.repository if access.repository != null }
}

output "backup" {
  description = "Where the backups go, and the credential of each writer and of \"restore\"; null when none."
  value = var.backup == null ? null : {
    endpoint = "https://s3.${lower(var.backup.region)}.io.cloud.ovh.net"
    region   = lower(var.backup.region)
    buckets  = { for name, bucket in ovh_cloud_storage_object_bucket.backup : name => bucket.name }
    accesses = {
      for name, credential in ovh_cloud_project_user_s3_credential.backup : name => {
        access_key_id     = credential.access_key_id
        secret_access_key = credential.secret_access_key
      }
    }
  }
  sensitive = true
}

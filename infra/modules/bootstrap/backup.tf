# --- backups ---------------------------------------------------------------

# Two buckets that differ by how long they keep what they get: every copy for a few days, and
# three a day for longer. Object lock keeps each version for that time: a server that is taken
# cannot remove the copies that it already sent.
locals {
  backup_buckets = var.backup == null ? {} : var.backup.retention_days
  backup_writers = var.backup == null ? toset([]) : var.backup.writers

  # OVHcloud reads the ACLs of what a policy does not mention, and they may give rights to who
  # sent an object: everything but sending is refused by name.
  backup_refused = [
    "s3:BypassGovernanceRetention",
    "s3:DeleteBucket",
    "s3:DeleteObject",
    "s3:GetObject",
    "s3:GetObjectAcl",
    "s3:ListAllMyBuckets",
    "s3:ListBucket",
    "s3:ListBucketVersions",
    "s3:PutBucketAcl",
    "s3:PutBucketObjectLockConfiguration",
    "s3:PutBucketVersioning",
    "s3:PutLifecycleConfiguration",
    "s3:PutObjectAcl",
    "s3:PutObjectLegalHold",
    "s3:PutObjectRetention",
  ]
}

# Owns the buckets, which gives every right on them, and has no credential: nobody can be it.
resource "ovh_cloud_project_user" "backup_owner" {
  count = var.backup == null ? 0 : 1

  service_name = local.project_id
  description  = "${var.backup.bucket_prefix}-owner"
  role_names   = ["objectstore_operator"]
}

resource "ovh_cloud_storage_object_bucket" "backup" {
  for_each = local.backup_buckets

  service_name  = local.project_id
  name          = "${var.backup.bucket_prefix}-${each.key}"
  region        = upper(var.backup.region)
  owner_user_id = ovh_cloud_project_user.backup_owner[0].id

  versioning = {
    status = "ENABLED"
  }

  encryption = {
    algorithm = "AES256"
  }

  # An administrator can shorten it, but no credential made here can.
  object_lock = {
    mode           = "GOVERNANCE"
    retention_days = each.value
  }

  tags = {
    managed_by = "terragrunt"
    purpose    = "backup"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "ovh_cloud_storage_object_bucket_lifecycle" "backup" {
  for_each = local.backup_buckets

  service_name = local.project_id
  bucket_id    = ovh_cloud_storage_object_bucket.backup[each.key].id

  # An expired copy is first hidden by a delete marker, then removed a day later. The marker
  # that is left goes with the second rule, which cannot be in the first one.
  rules = [
    {
      id     = "expire-copies"
      status = "ENABLED"
      expiration = {
        days = each.value
      }
      noncurrent_version_expiration = {
        noncurrent_days = 1
      }
      abort_incomplete_multipart_upload = {
        days_after_initiation = 1
      }
    },
    {
      id     = "remove-markers"
      status = "ENABLED"
      expiration = {
        expired_object_delete_marker = true
      }
    },
  ]
}

# One for each program that sends its copies, and "restore", which only reads them.
resource "ovh_cloud_project_user" "backup" {
  for_each = var.backup == null ? toset([]) : setunion(local.backup_writers, ["restore"])

  service_name = local.project_id
  description  = "${var.backup.bucket_prefix}-${each.key}"
  role_names   = ["objectstore_operator"]
}

resource "ovh_cloud_project_user_s3_credential" "backup" {
  for_each = ovh_cloud_project_user.backup

  service_name = local.project_id
  user_id      = each.value.id
}

resource "ovh_cloud_project_user_s3_policy" "backup_writer" {
  for_each = local.backup_writers

  service_name = local.project_id
  user_id      = ovh_cloud_project_user.backup[each.key].id

  policy = jsonencode({
    Statement = [
      {
        Sid      = "send"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:AbortMultipartUpload"]
        Resource = [for name in keys(local.backup_buckets) : "arn:aws:s3:::${var.backup.bucket_prefix}-${name}/${each.key}/*"]
      },
      {
        Sid      = "nothing-else"
        Effect   = "Deny"
        Action   = local.backup_refused
        Resource = ["*"]
      },
    ]
  })
}

resource "ovh_cloud_project_user_s3_policy" "backup_restore" {
  count = var.backup == null ? 0 : 1

  service_name = local.project_id
  user_id      = ovh_cloud_project_user.backup["restore"].id

  policy = jsonencode({
    Statement = [
      {
        Sid      = "read"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = [for name in keys(local.backup_buckets) : "arn:aws:s3:::${var.backup.bucket_prefix}-${name}/*"]
      },
      {
        Sid      = "list"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:ListBucketVersions", "s3:GetBucketLocation"]
        Resource = [for name in keys(local.backup_buckets) : "arn:aws:s3:::${var.backup.bucket_prefix}-${name}"]
      },
    ]
  })
}

# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Offline tests of the storage of the backups: the provider is mocked, no
# OVHcloud credential or network access is needed.

mock_provider "ovh" {}

variables {
  project_id    = "0123456789abcdef0123456789abcdef"
  bucket_name   = "test-tfstate"
  bucket_region = "gra"

  backup = {
    bucket_prefix  = "test-backup"
    region         = "gra"
    writers        = ["database", "secrets"]
    retention_days = { recent = 3, daily = 35 }
  }
}

run "none_by_default" {
  command = plan

  variables {
    backup = null
  }

  assert {
    condition = (
      length(ovh_cloud_storage_object_bucket.backup) == 0
      && length(ovh_cloud_project_user.backup) == 0
      && length(ovh_cloud_project_user.backup_owner) == 0
      && nonsensitive(output.backup) == null
    )
    error_message = "nothing about the backups is expected by default"
  }
}

run "every_copy_is_locked_until_it_expires" {
  command = plan

  assert {
    condition = {
      for name, bucket in ovh_cloud_storage_object_bucket.backup :
      bucket.name => [bucket.region, bucket.versioning.status, bucket.encryption.algorithm, bucket.object_lock.mode, tostring(bucket.object_lock.retention_days)]
      } == {
      test-backup-recent = ["GRA", "ENABLED", "AES256", "GOVERNANCE", "3"]
      test-backup-daily  = ["GRA", "ENABLED", "AES256", "GOVERNANCE", "35"]
    }
    error_message = "each bucket must be versioned, encrypted, and lock its copies"
  }

  assert {
    condition = {
      for name, lifecycle in ovh_cloud_storage_object_bucket_lifecycle.backup :
      name => lifecycle.rules[0].expiration.days
    } == { recent = 3, daily = 35 }
    error_message = "a copy must expire once its lock ends"
  }

  assert {
    condition = alltrue([
      for lifecycle in ovh_cloud_storage_object_bucket_lifecycle.backup :
      lifecycle.rules[1].expiration.expired_object_delete_marker
    ])
    error_message = "the markers of the expired copies must go away"
  }
}

run "a_writer_only_adds_copies_under_its_name" {
  command = plan

  assert {
    condition = {
      for name, user in ovh_cloud_project_user_s3_policy.backup_writer :
      name => [for statement in jsondecode(user.policy).Statement : [statement.Action, statement.Resource] if statement.Effect == "Allow"]
      } == {
      for name in ["database", "secrets"] : name => [[
        ["s3:PutObject", "s3:AbortMultipartUpload"],
        ["arn:aws:s3:::test-backup-daily/${name}/*", "arn:aws:s3:::test-backup-recent/${name}/*"],
      ]]
    }
    error_message = "a writer may only send copies, under its own name"
  }

  assert {
    condition = alltrue([
      for user in ovh_cloud_project_user_s3_policy.backup_writer : length(setsubtract(
        ["s3:DeleteObject", "s3:GetObject", "s3:ListBucketVersions", "s3:BypassGovernanceRetention", "s3:PutObjectRetention"],
        flatten([for statement in jsondecode(user.policy).Statement : statement.Action if statement.Effect == "Deny"]),
      )) == 0
    ])
    error_message = "a writer must be refused by name what the ACLs could give it"
  }
}

run "the_restore_only_reads" {
  command = plan

  assert {
    condition = toset(flatten([
      for statement in jsondecode(ovh_cloud_project_user_s3_policy.backup_restore[0].policy).Statement : statement.Action
    ])) == toset(["s3:GetObject", "s3:ListBucket", "s3:ListBucketVersions", "s3:GetBucketLocation"])
    error_message = "the access of the restore must not write"
  }
}

run "the_owner_of_the_buckets_has_no_credential" {
  command = apply

  assert {
    condition     = toset(keys(ovh_cloud_project_user_s3_credential.backup)) == toset(["database", "secrets", "restore"])
    error_message = "only the writers and the restore have a credential"
  }

  assert {
    condition = alltrue([
      for bucket in ovh_cloud_storage_object_bucket.backup :
      bucket.owner_user_id == ovh_cloud_project_user.backup_owner[0].id
    ])
    error_message = "the owner of the buckets has every right on them: it must be the user without a credential"
  }

  assert {
    condition = (
      nonsensitive(output.backup.endpoint) == "https://s3.gra.io.cloud.ovh.net"
      && nonsensitive(output.backup.buckets) == { recent = "test-backup-recent", daily = "test-backup-daily" }
      && nonsensitive(toset(keys(output.backup.accesses))) == toset(["database", "secrets", "restore"])
    )
    error_message = "the output must hold what the server and the owner need"
  }
}

run "rejects_a_writer_that_would_leave_its_prefix" {
  command = plan

  variables {
    backup = { bucket_prefix = "test", region = "gra", writers = ["a/*"], retention_days = { recent = 3 } }
  }

  expect_failures = [var.backup]
}

run "rejects_an_empty_retention" {
  command = plan

  variables {
    backup = { bucket_prefix = "test", region = "gra", writers = ["a"], retention_days = { recent = 0 } }
  }

  expect_failures = [var.backup]
}

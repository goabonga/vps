# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Offline tests of the accesses of the pipelines: the provider is mocked, no
# OVHcloud credential or network access is needed.

mock_provider "ovh" {}

variables {
  project_id    = "0123456789abcdef0123456789abcdef"
  bucket_name   = "test-tfstate"
  bucket_region = "gra"

  ci_access = {
    ansible-test-plan = {
      write = ["plans/ansible-test/"]
    }
    terragrunt-test-plan = {
      read  = ["test/vps/"]
      write = ["plans/terragrunt-test/"]
      iam_policies = {
        vps = {
          resources = ["urn:v1:eu:resource:vps:test"]
          allow     = ["vps:apiovh:get"]
        }
      }
    }
    terragrunt-test-apply = {
      read  = ["test/vps/", "plans/terragrunt-test/"]
      write = ["test/vps/"]
    }
  }
}

run "none_by_default" {
  command = plan

  variables {
    ci_access = {}
  }

  assert {
    condition     = length(ovh_cloud_project_user.ci) == 0 && length(data.ovh_me.account) == 0
    error_message = "no access is expected by default"
  }
}

run "each_access_is_limited_to_its_prefixes" {
  command = plan

  assert {
    condition = jsondecode(ovh_cloud_project_user_s3_policy.ci["terragrunt-test-plan"].policy).Statement == [
      {
        Sid      = "list"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetBucketLocation"]
        Resource = ["arn:aws:s3:::test-tfstate"]
      },
      {
        Sid      = "read"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["arn:aws:s3:::test-tfstate/test/vps/*"]
      },
      {
        Sid      = "write"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:ListMultipartUploadParts", "s3:AbortMultipartUpload"]
        Resource = ["arn:aws:s3:::test-tfstate/plans/terragrunt-test/*"]
      },
    ]
    error_message = "the plan must read its state and only write its plans"
  }

  assert {
    condition = [
      for statement in jsondecode(ovh_cloud_project_user_s3_policy.ci["ansible-test-plan"].policy).Statement :
      statement.Sid
    ] == ["write"]
    error_message = "an access that reads nothing must only write"
  }
}

run "only_the_lock_of_a_state_can_be_deleted" {
  command = plan

  assert {
    condition = {
      for name, user in ovh_cloud_project_user_s3_policy.ci : name => flatten([
        for statement in jsondecode(user.policy).Statement : statement.Resource
        if contains(statement.Action, "s3:DeleteObject")
      ])
      } == {
      ansible-test-plan     = []
      terragrunt-test-plan  = []
      terragrunt-test-apply = ["arn:aws:s3:::test-tfstate/test/vps/*.tflock"]
    }
    error_message = "only the access that writes a state may delete, and only its lock"
  }
}

run "an_oauth2_client_only_when_it_has_rights" {
  command = plan

  assert {
    condition     = keys(ovh_me_api_oauth2_client.ci) == ["terragrunt-test-plan"]
    error_message = "only the access with IAM policies needs an OAuth2 client"
  }

  assert {
    condition     = ovh_iam_policy.ci["terragrunt-test-plan/vps"].allow == toset(["vps:apiovh:get"])
    error_message = "the policy must only allow what the access asks for"
  }

  assert {
    condition = {
      for name, secrets in output.ci_credentials : name => keys(secrets)
      } == {
      ansible-test-plan     = ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]
      terragrunt-test-apply = ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]
      terragrunt-test-plan  = ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "OVH_CLIENT_ID", "OVH_CLIENT_SECRET"]
    }
    error_message = "each environment must only get the secrets it uses"
  }
}

run "rejects_the_state_of_the_bootstrap" {
  command = plan

  variables {
    ci_access = { test = { read = ["test/bootstrap/"] } }
  }

  expect_failures = [var.ci_access]
}

run "rejects_a_whole_environment" {
  command = plan

  variables {
    ci_access = { test = { read = ["test/"] } }
  }

  expect_failures = [var.ci_access]
}

run "rejects_a_wildcard" {
  command = plan

  variables {
    ci_access = { test = { write = ["test/*/"] } }
  }

  expect_failures = [var.ci_access]
}

run "rejects_an_access_without_prefix" {
  command = plan

  variables {
    ci_access = { test = {} }
  }

  expect_failures = [var.ci_access]
}

run "an_access_may_belong_to_another_repository" {
  command = plan

  variables {
    ci_access = {
      here  = { read = ["test/vps/"] }
      there = { repository = "owner/other", read = ["other/test/"] }
    }
  }

  assert {
    condition     = output.ci_repositories == { there = "owner/other" }
    error_message = "only the access of another repository must name it"
  }
}

run "rejects_a_repository_without_owner" {
  command = plan

  variables {
    ci_access = { test = { repository = "other", read = ["other/test/"] } }
  }

  expect_failures = [var.ci_access]
}

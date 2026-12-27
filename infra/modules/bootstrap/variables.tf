variable "project_id" {
  description = "Id of an existing Public Cloud project. Exactly one of project_id and order_project must be set."
  type        = string
  default     = null
}

variable "order_project" {
  description = <<-EOT
    Orders a new Public Cloud project instead of using an existing one.
    Needs a default payment method on the OVHcloud account. `ovh_subsidiary`
    defaults to the one of the account.
  EOT
  type = object({
    description    = string
    ovh_subsidiary = optional(string)
    plan_code      = optional(string, "project.2018")
  })
  default = null
}

variable "bucket_name" {
  description = "Name of the Object Storage bucket holding the Terraform states."
  type        = string
}

variable "bucket_region" {
  description = "Region of the bucket (e.g. gra); upper-cased for the API."
  type        = string
}

variable "bucket_versioning" {
  description = "Enable versioning on the bucket, to recover previous states."
  type        = bool
  default     = true
}

variable "bucket_encryption" {
  description = "Server-side encryption algorithm of the bucket (AES256 or PLAINTEXT)."
  type        = string
  default     = "AES256"
}

variable "bucket_tags" {
  description = "Tags of the bucket."
  type        = map(string)
  default = {
    managed_by = "terragrunt"
    purpose    = "terraform-state"
  }
}

variable "plans_retention_days" {
  description = <<-EOT
    Days after which the plans stored under plans/ in the bucket are deleted
    (the terragrunt-plan workflow writes them there). Their previous versions
    go one day later. The states are never concerned. null keeps the plans
    forever.
  EOT
  type        = number
  default     = 7

  validation {
    condition     = var.plans_retention_days == null || try(var.plans_retention_days >= 1, false)
    error_message = "plans_retention_days must be null or at least 1."
  }
}

variable "user_description" {
  description = "Description of the user that accesses the bucket."
  type        = string
  default     = "terraform state"
}

variable "oauth2_client" {
  description = <<-EOT
    Creates an OAuth2 service account (client credentials flow) for the
    day-to-day Terragrunt runs, so they do not need the bootstrap
    credentials. Null creates none. It has no right until iam_policies
    grants some.
  EOT
  type = object({
    name        = string
    description = optional(string, "Terragrunt runs of ovh-tf")
  })
  default = null
}

variable "iam_policies" {
  description = <<-EOT
    IAM policies granted to the OAuth2 client, by name: the URNs of the
    resources and the actions allowed on them (e.g. vps:apiovh:*). Ignored
    when oauth2_client is null.
  EOT
  type = map(object({
    resources = list(string)
    allow     = list(string)
  }))
  default = {}
}

variable "ci_access" {
  description = <<-EOT
    Accesses of the pipelines, by GitHub environment. Each one gets its own
    S3 credential, limited to the prefixes of the bucket it may `read` and
    `write` (e.g. production/vps/; writing a state includes removing its lock),
    and its own OAuth2 service account when
    `iam_policies` grants it something (same format as iam_policies). The
    state of the bootstrap holds every credential: no access can reach it.
    `repository` (owner/name) is the one of the GitHub environment, when it is
    not the one of this configuration.
  EOT
  type = map(object({
    repository = optional(string)
    read       = optional(list(string), [])
    write      = optional(list(string), [])
    iam_policies = optional(map(object({
      resources = list(string)
      allow     = list(string)
    })), {})
  }))
  default = {}

  validation {
    condition = alltrue([
      for access in var.ci_access : length(concat(access.read, access.write)) > 0
    ])
    error_message = "Each access needs at least one prefix to read or write."
  }

  validation {
    condition = alltrue([
      for access in var.ci_access :
      access.repository == null || can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", access.repository))
    ])
    error_message = "A repository is written owner/name."
  }

  # At least two levels: a single one (production/) would cover the state of
  # the bootstrap (production/bootstrap/).
  validation {
    condition = alltrue(flatten([
      for access in var.ci_access : [
        for prefix in concat(access.read, access.write) :
        can(regex("^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)+/$", prefix)) && !can(regex("^[^/]+/bootstrap/", prefix))
      ]
    ]))
    error_message = "A prefix has at least two levels, ends with a slash, has no wildcard and is not the one of the bootstrap state (e.g. production/vps/)."
  }
}

variable "backup" {
  description = <<-EOT
    Creates the buckets of the backups, `<bucket_prefix>-<name>` for each name of
    `retention_days`: how many days a copy is locked, then kept. Each of `writers` gets a
    credential that may only add copies under `<writer>/`, and "restore" one that may only
    read them. Null creates nothing. Object lock is armed when a bucket is created: a
    retention can change later, but the lock cannot go away.
  EOT
  type = object({
    bucket_prefix  = string
    region         = string
    writers        = set(string)
    retention_days = map(number)
  })
  default = null

  validation {
    condition     = var.backup == null || try(alltrue([for days in values(var.backup.retention_days) : days >= 1]), false)
    error_message = "A copy is kept at least one day."
  }

  validation {
    condition     = var.backup == null || try(alltrue([for name in var.backup.writers : can(regex("^[a-z][a-z0-9-]*$", name)) && name != "restore"]), false)
    error_message = "A writer is named with lowercase letters, digits and hyphens, and is not \"restore\"."
  }
}

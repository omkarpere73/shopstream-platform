variable "enabled" {
  description = "Create the instance, database and users. Off by default: Cloud SQL costs money while it exists."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "GCP project that owns the instance."
  type        = string
}

variable "region" {
  description = "Region of the instance, for example asia-south1."
  type        = string
}

variable "name_prefix" {
  description = "Instance name prefix. A random suffix is added: the docs disagree on whether a deleted name can be reused at once, and a suffix is safe either way."
  type        = string
}

variable "database_name" {
  description = "Database to create (UTF8; Datastream does not support SQL_ASCII sources)."
  type        = string
}

variable "database_version" {
  description = "Postgres major version. Datastream supports 10 and later; Cloud SQL offers 17."
  type        = string
  default     = "POSTGRES_17"
}

variable "tier" {
  description = "Machine tier. Custom 1 vCPU and 3.75 GB: small, not shared-core (shared-core support for logical decoding was not checked)."
  type        = string
  default     = "db-custom-1-3840"
}

variable "disk_size_gb" {
  description = "Data disk size in GB. Autoresize is off so the disk cannot grow unnoticed."
  type        = number
  default     = 10
}

variable "authorized_networks" {
  description = "Name to CIDR of addresses allowed to connect to the public IP."
  type        = map(string)
  default     = {}
}

variable "admin_user" {
  description = "Built-in admin user for the applier and the replication setup."
  type        = string
  default     = "shopstream_admin"
}

variable "datastream_user" {
  description = "Built-in user that Datastream connects as."
  type        = string
  default     = "datastream"
}

variable "labels" {
  description = "Labels for cost tracking. Must include env, owner and project."
  type        = map(string)
}

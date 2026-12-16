variable "project_id" {
  description = "GCP project that this environment deploys into."
  type        = string
  default     = "shopstream-dev"
}

variable "region" {
  description = "Default GCP region for regional resources (verified in design doc section 4.5)."
  type        = string
  default     = "asia-south1"
}

variable "labels" {
  description = "Labels applied to every labelable resource (cost tracking)."
  type        = map(string)
  default = {
    env     = "dev"
    owner   = "omkar"
    project = "shopstream"
  }

  validation {
    condition     = alltrue([for k in ["env", "owner", "project"] : contains(keys(var.labels), k)])
    error_message = "labels must include the keys env, owner and project."
  }
}

variable "streaming_cluster_enabled" {
  description = "Create the Dataproc streaming cluster. Off by default; on only for a session."
  type        = bool
  default     = false
}

variable "cdc_enabled" {
  description = "Create Cloud SQL and the Datastream connection profiles. Off by default; on only for a session."
  type        = bool
  default     = false
}

variable "cdc_stream_enabled" {
  description = "Create the Datastream stream. Only after the publication and replication slot exist."
  type        = bool
  default     = false
}

variable "admin_ip_cidr" {
  description = "My public address as a /32, so my laptop can reach Cloud SQL. Pass it at apply time; never commit it."
  type        = string
  default     = ""

  validation {
    condition     = var.admin_ip_cidr == "" || can(cidrhost(var.admin_ip_cidr, 0))
    error_message = "admin_ip_cidr must be empty or a CIDR such as 203.0.113.7/32."
  }
}

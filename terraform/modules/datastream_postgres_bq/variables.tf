variable "enabled" {
  description = "Create the two connection profiles. Profiles are free; the stream is not (see stream_enabled)."
  type        = bool
  default     = false
}

variable "stream_enabled" {
  description = "Create the stream. Only after the source has its publication and replication slot, or creation fails validation."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "GCP project."
  type        = string
}

variable "region" {
  description = "Datastream location, for example asia-south1. The BigQuery dataset must be in the same region."
  type        = string
}

variable "name_prefix" {
  description = "Prefix for profile and stream ids."
  type        = string
}

variable "source_hostname" {
  description = "Public IP address of the source database."
  type        = string
  default     = null
}

variable "source_port" {
  description = "Source database port."
  type        = number
  default     = 5432
}

variable "source_database" {
  description = "Source database name."
  type        = string
}

variable "source_username" {
  description = "Source user with REPLICATION and SELECT."
  type        = string
}

variable "source_password" {
  description = "Password of the source user."
  type        = string
  sensitive   = true
  default     = null
}

variable "publication" {
  description = "Postgres publication name."
  type        = string
}

variable "replication_slot" {
  description = "Postgres replication slot name. One slot per stream."
  type        = string
}

variable "schema" {
  description = "Source schema to replicate."
  type        = string
  default     = "public"
}

variable "tables" {
  description = "Tables to replicate. Each needs a primary key for merge mode."
  type        = list(string)
}

variable "bigquery_dataset_id" {
  description = "Existing BigQuery dataset that receives every table (single target dataset)."
  type        = string
}

variable "data_freshness" {
  description = "Merge-mode staleness limit. Lower is fresher and costs more BigQuery processing. 60s is a starting guess for goal G3, to be measured."
  type        = string
  default     = "60s"
}

variable "labels" {
  description = "Labels for cost tracking. Must include env, owner and project."
  type        = map(string)
}

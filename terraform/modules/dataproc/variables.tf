variable "enabled" {
  description = "Create the cluster. The IAM binding exists either way."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "GCP project that owns the cluster."
  type        = string
}

variable "region" {
  description = "Region of the cluster, for example asia-south1."
  type        = string
}

variable "zone" {
  description = "Zone for the single node, for example asia-south1-a."
  type        = string
}

variable "cluster_name" {
  description = "Name of the cluster."
  type        = string
}

variable "machine_type" {
  description = "Always explicit: image 3.0 picks a flexible VM list when this is unset."
  type        = string
  default     = "n2-standard-4"
}

variable "image_version" {
  description = "Dataproc image. 3.0 ships Spark 4.1.2, Java 21, Python 3.12."
  type        = string
  default     = "3.0-debian13"
}

variable "boot_disk_type" {
  description = "Boot disk type. pd-standard is the cheapest; this job is not disk-heavy."
  type        = string
  default     = "pd-standard"
}

variable "boot_disk_size_gb" {
  description = "Boot disk size in GB."
  type        = number
  default     = 50
}

variable "service_account_email" {
  description = "Service account the cluster VMs run as."
  type        = string
}

variable "internal_ip_only" {
  description = "true: no external IPs (needs jars reachable without internet)."
  type        = bool
}

variable "idle_delete_ttl" {
  description = "Delete the cluster after this long with no running job."
  type        = string
  default     = "3600s"
}

variable "auto_delete_after" {
  description = "Hard cap: delete the cluster this long after the plan that created it."
  type        = string
  default     = "5h"
}

variable "labels" {
  description = "Labels for cost tracking. Must include env, owner and project."
  type        = map(string)
}

variable "optional_components" {
  description = "Dataproc optional components. ICEBERG adds Iceberg 1.11.0 on image 3.0."
  type        = list(string)
  default     = ["ICEBERG"]
}

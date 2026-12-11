# Known gap (ticket #92): roles/dataproc.worker includes storage.objects.* and is granted
# on the project, so pipeline-sa can read and write every bucket in the project, not only
# the four pipeline buckets. The docs' fix is a custom role with narrower storage
# permissions. Accepted for dev; revisit in hardening.
resource "google_project_iam_member" "worker" {
  project = var.project_id
  role    = "roles/dataproc.worker"
  member  = "serviceAccount:${var.service_account_email}"
}

# Single node: one master, zero workers. Exists only when enabled, so a plain apply
# with enabled = false deletes it. The lifecycle settings delete a forgotten cluster.
resource "google_dataproc_cluster" "this" {
  count = var.enabled ? 1 : 0

  name    = var.cluster_name
  project = var.project_id
  region  = var.region
  labels  = var.labels

  cluster_config {
    master_config {
      num_instances = 1
      machine_type  = var.machine_type

      disk_config {
        boot_disk_type    = var.boot_disk_type
        boot_disk_size_gb = var.boot_disk_size_gb
      }
    }

    software_config {
      image_version       = var.image_version
      optional_components = var.optional_components
      override_properties = {
        "dataproc:dataproc.allow.zero.workers" = "true"
      }
    }

    gce_cluster_config {
      zone                   = var.zone
      service_account        = var.service_account_email
      service_account_scopes = ["cloud-platform"]
      internal_ip_only       = var.internal_ip_only
    }

    # Provider 7.46.2 has no auto_delete_ttl (checked in its schema), so the cap is an
    # absolute time fixed at creation. ignore_changes stops a new time on every plan.
    lifecycle_config {
      idle_delete_ttl  = var.idle_delete_ttl
      auto_delete_time = timeadd(plantimestamp(), var.auto_delete_after)
    }
  }

  lifecycle {
    ignore_changes = [cluster_config[0].lifecycle_config[0].auto_delete_time]
  }

  depends_on = [google_project_iam_member.worker]
}

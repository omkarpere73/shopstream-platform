# Cloud SQL for PostgreSQL as the CDC source (ticket #104, ADR-012).
# Everything exists only when enabled, so a plain apply with enabled = false removes it.
# Passwords are generated here and live in Terraform state (ADR-012 records the trade-off).

resource "random_id" "suffix" {
  count       = var.enabled ? 1 : 0
  byte_length = 3
}

resource "random_password" "admin" {
  count   = var.enabled ? 1 : 0
  length  = 24
  special = false
}

resource "random_password" "datastream" {
  count   = var.enabled ? 1 : 0
  length  = 24
  special = false
}

resource "google_sql_database_instance" "this" {
  count = var.enabled ? 1 : 0

  name             = "${var.name_prefix}-${random_id.suffix[0].hex}"
  project          = var.project_id
  region           = var.region
  database_version = var.database_version

  # Terraform-level guard. With true, destroy would fail and teardown would hang.
  deletion_protection = false

  settings {
    tier              = var.tier
    edition           = "ENTERPRISE"
    availability_type = "ZONAL"
    disk_type         = "PD_HDD"
    disk_size         = var.disk_size_gb
    disk_autoresize   = false
    user_labels       = var.labels

    backup_configuration {
      enabled = false
    }

    ip_configuration {
      ipv4_enabled = true

      dynamic "authorized_networks" {
        for_each = var.authorized_networks
        content {
          name  = authorized_networks.key
          value = authorized_networks.value
        }
      }
    }

    # Cloud SQL's name for wal_level = logical (Datastream docs).
    database_flags {
      name  = "cloudsql.logical_decoding"
      value = "on"
    }
  }
}

resource "google_sql_database" "this" {
  count = var.enabled ? 1 : 0

  name      = var.database_name
  project   = var.project_id
  instance  = google_sql_database_instance.this[0].name
  charset   = "UTF8"
  collation = "en_US.UTF8"
}

resource "google_sql_user" "admin" {
  count = var.enabled ? 1 : 0

  name     = var.admin_user
  project  = var.project_id
  instance = google_sql_database_instance.this[0].name
  password = random_password.admin[0].result

  # The instance is deleted as a whole; dropping roles first fails when they own objects.
  deletion_policy = "ABANDON"
}

resource "google_sql_user" "datastream" {
  count = var.enabled ? 1 : 0

  name     = var.datastream_user
  project  = var.project_id
  instance = google_sql_database_instance.this[0].name
  password = random_password.datastream[0].result

  # The instance is deleted as a whole; dropping roles first fails when they own objects.
  deletion_policy = "ABANDON"
}

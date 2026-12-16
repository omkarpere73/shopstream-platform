# Datastream from Postgres to BigQuery in merge mode (ticket #104, ADR-012).
# Connectivity is the default: public IP allowlist. The source must allow the Datastream
# addresses for the region; the environment passes them to the Cloud SQL module.

resource "google_datastream_connection_profile" "source" {
  count = var.enabled ? 1 : 0

  connection_profile_id = "${var.name_prefix}-pg-source"
  project               = var.project_id
  location              = var.region
  display_name          = "ShopStream Postgres source"
  labels                = var.labels

  postgresql_profile {
    hostname = var.source_hostname
    port     = var.source_port
    username = var.source_username
    password = var.source_password
    database = var.source_database
  }
}

resource "google_datastream_connection_profile" "destination" {
  count = var.enabled ? 1 : 0

  connection_profile_id = "${var.name_prefix}-bq-destination"
  project               = var.project_id
  location              = var.region
  display_name          = "ShopStream BigQuery destination"
  labels                = var.labels

  bigquery_profile {}
}

resource "google_datastream_stream" "this" {
  count = var.enabled && var.stream_enabled ? 1 : 0

  stream_id     = "${var.name_prefix}-cdc"
  project       = var.project_id
  location      = var.region
  display_name  = "ShopStream Postgres to BigQuery"
  labels        = var.labels
  desired_state = "RUNNING"

  source_config {
    source_connection_profile = google_datastream_connection_profile.source[0].id

    postgresql_source_config {
      publication      = var.publication
      replication_slot = var.replication_slot

      include_objects {
        postgresql_schemas {
          schema = var.schema

          dynamic "postgresql_tables" {
            for_each = toset(var.tables)
            content {
              table = postgresql_tables.value
            }
          }
        }
      }
    }
  }

  destination_config {
    destination_connection_profile = google_datastream_connection_profile.destination[0].id

    bigquery_destination_config {
      data_freshness = var.data_freshness

      single_target_dataset {
        dataset_id = "${var.project_id}:${var.bigquery_dataset_id}"
      }

      merge {}
    }
  }

  backfill_all {}
}

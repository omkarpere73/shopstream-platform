locals {
  # Makes bucket names globally unique. Same suffix as the state bucket. Not a secret.
  name_suffix = "14a27a"
}

resource "google_project_service" "apis" {
  for_each = toset([
    "bigquery.googleapis.com",
    "compute.googleapis.com",
    "dataproc.googleapis.com",
    "datastream.googleapis.com",
    "iam.googleapis.com",
    "pubsub.googleapis.com",
    "sqladmin.googleapis.com",
    "storage.googleapis.com",
  ])

  project = var.project_id
  service = each.key

  # Never disable an API on destroy: storage.googleapis.com is also used by the state bucket.
  disable_on_destroy = false
}

module "storage" {
  source = "../../modules/storage"

  project_id    = var.project_id
  location      = var.region
  name_suffix   = local.name_suffix
  purposes      = toset(["bronze", "silver", "deadletter", "checkpoints"])
  force_destroy = true
  labels        = var.labels

  depends_on = [google_project_service.apis]
}

module "bigquery" {
  source = "../../modules/bigquery"

  project_id                 = var.project_id
  location                   = var.region
  dataset_ids                = toset(["bronze_cdc", "silver_core", "gold_marts"])
  delete_contents_on_destroy = true
  labels                     = var.labels

  depends_on = [google_project_service.apis]
}

module "iam" {
  source = "../../modules/iam"

  project_id = var.project_id
  service_accounts = {
    "pipeline-sa" = "Runs the streaming and batch jobs. No roles yet; roles are added on the resource that needs them."
  }

  depends_on = [google_project_service.apis]
}

module "pubsub" {
  source = "../../modules/pubsub"

  project_id         = var.project_id
  region             = var.region
  topic_name         = "clickstream-events"
  subscription_name  = "clickstream-events-spark"
  subscriber_members = ["serviceAccount:${module.iam.service_account_emails["pipeline-sa"]}"]
  labels             = var.labels

  depends_on = [google_project_service.apis]
}

module "dataproc" {
  source = "../../modules/dataproc"

  enabled               = var.streaming_cluster_enabled
  project_id            = var.project_id
  region                = var.region
  zone                  = "${var.region}-a"
  cluster_name          = "shopstream-dev-streaming"
  service_account_email = module.iam.service_account_emails["pipeline-sa"]
  # Dev only: external IPs so --packages can fetch the connector from Maven Central.
  # Image 2.2+ defaults to internal IPs, which reach Google APIs but not Maven.
  internal_ip_only = false
  labels           = var.labels

  depends_on = [google_project_service.apis]
}

locals {
  # Datastream public addresses for Mumbai (asia-south1), from the Datastream docs page
  # "IP allowlists and regions", checked 12 Dec 2026. Check the page again before relying on it.
  datastream_ips = [
    "34.93.10.146",
    "35.200.143.183",
    "34.93.118.120",
    "35.200.183.209",
    "34.93.102.253",
  ]

  cdc_authorized_networks = merge(
    { for ip in local.datastream_ips : "datastream-${replace(ip, ".", "-")}" => "${ip}/32" },
    var.admin_ip_cidr == "" ? {} : { "admin" = var.admin_ip_cidr },
  )
}

module "cloudsql" {
  source = "../../modules/cloudsql_postgres"

  enabled             = var.cdc_enabled
  project_id          = var.project_id
  region              = var.region
  name_prefix         = "shopstream-dev-oltp"
  database_name       = "shopstream"
  authorized_networks = local.cdc_authorized_networks
  labels              = var.labels

  depends_on = [google_project_service.apis]
}

module "datastream" {
  source = "../../modules/datastream_postgres_bq"

  enabled          = var.cdc_enabled && var.cdc_stream_enabled
  stream_enabled   = var.cdc_stream_enabled
  project_id       = var.project_id
  region           = var.region
  name_prefix      = "shopstream-dev"
  source_hostname  = module.cloudsql.public_ip_address
  source_database  = module.cloudsql.database_name
  source_username  = module.cloudsql.datastream_user
  source_password  = module.cloudsql.datastream_password
  publication      = "shopstream_pub"
  replication_slot = "shopstream_slot"
  tables           = ["customers", "orders"]
  # Same dataset as module.bigquery creates above.
  bigquery_dataset_id = "bronze_cdc"
  labels              = var.labels

  depends_on = [google_project_service.apis, module.bigquery]
}

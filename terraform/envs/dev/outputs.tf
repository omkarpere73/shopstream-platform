output "bucket_names" {
  description = "Buckets created in this environment."
  value       = module.storage.bucket_names
}

output "dataset_ids" {
  description = "BigQuery datasets created in this environment."
  value       = module.bigquery.dataset_ids
}

output "service_account_emails" {
  description = "Service accounts created in this environment."
  value       = module.iam.service_account_emails
}

output "pubsub_topic_name" {
  description = "Clickstream topic created in this environment."
  value       = module.pubsub.topic_name
}

output "pubsub_subscription_name" {
  description = "Subscription the Spark job reads from."
  value       = module.pubsub.subscription_name
}

output "dataproc_cluster_name" {
  description = "Streaming cluster name, or null when the cluster is switched off."
  value       = module.dataproc.cluster_name
}

output "cdc_instance_name" {
  description = "Cloud SQL instance name, or null when switched off."
  value       = module.cloudsql.instance_name
}

output "cdc_public_ip" {
  description = "Cloud SQL public address, or null when switched off."
  value       = module.cloudsql.public_ip_address
}

output "cdc_database_name" {
  description = "Source database name."
  value       = module.cloudsql.database_name
}

output "cdc_admin_user" {
  description = "Admin user for the applier and the replication setup."
  value       = module.cloudsql.admin_user
}

output "cdc_admin_password" {
  description = "Admin password. Read with terraform output -raw cdc_admin_password."
  value       = module.cloudsql.admin_password
  sensitive   = true
}

output "cdc_datastream_user" {
  description = "Datastream user name."
  value       = module.cloudsql.datastream_user
}

output "cdc_stream_id" {
  description = "Datastream stream id, or null when switched off."
  value       = module.datastream.stream_id
}

output "cdc_datastream_password" {
  description = "Datastream user password, for the login test in the session script."
  value       = module.cloudsql.datastream_password
  sensitive   = true
}

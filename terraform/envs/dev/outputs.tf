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

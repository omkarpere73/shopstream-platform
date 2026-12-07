output "topic_name" {
  description = "Name of the clickstream topic."
  value       = google_pubsub_topic.this.name
}

output "subscription_name" {
  description = "Name of the subscription the Spark job reads from."
  value       = google_pubsub_subscription.this.name
}

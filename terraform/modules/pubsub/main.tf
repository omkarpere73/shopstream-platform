# No topic schema, on purpose (ticket #79). A schema rejects bad messages when they are
# published, but my simulator sends malformed events deliberately. They must reach Spark so
# they land in the dead-letter sink (ADR-008) and the accounting rule can be checked.

resource "google_pubsub_topic" "this" {
  name    = var.topic_name
  project = var.project_id
  labels  = var.labels

  message_storage_policy {
    allowed_persistence_regions = [var.region]
  }
}

resource "google_pubsub_subscription" "this" {
  name    = var.subscription_name
  project = var.project_id
  topic   = google_pubsub_topic.this.id
  labels  = var.labels

  ack_deadline_seconds       = var.ack_deadline_seconds
  message_retention_duration = var.message_retention_duration
  retain_acked_messages      = false

  # An empty ttl means the subscription never expires, so it survives the days between
  # my demo sessions.
  expiration_policy {
    ttl = ""
  }
}

# Least privilege: subscriber on this one subscription, not on the project.
resource "google_pubsub_subscription_iam_member" "subscriber" {
  for_each = toset(var.subscriber_members)

  project      = var.project_id
  subscription = google_pubsub_subscription.this.name
  role         = "roles/pubsub.subscriber"
  member       = each.value
}

# The connector describes the subscription before pulling (ticket #92 run: PERMISSION_DENIED
# with subscriber only). Viewer on this one subscription adds pubsub.subscriptions.get.
resource "google_pubsub_subscription_iam_member" "viewer" {
  for_each = toset(var.subscriber_members)

  project      = var.project_id
  subscription = google_pubsub_subscription.this.name
  role         = "roles/pubsub.viewer"
  member       = each.value
}

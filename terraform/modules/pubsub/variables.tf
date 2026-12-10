variable "project_id" {
  description = "GCP project that owns the topic and subscription."
  type        = string
}

variable "region" {
  description = "Region where Pub/Sub may store messages, for example asia-south1."
  type        = string
}

variable "topic_name" {
  description = "Name of the topic the simulator publishes to."
  type        = string
}

variable "subscription_name" {
  description = "Name of the subscription the Spark job reads from."
  type        = string
}

variable "ack_deadline_seconds" {
  description = "Seconds a reader has to acknowledge a message before it is sent again."
  type        = number
  default     = 60
}

variable "message_retention_duration" {
  description = "How long unacknowledged messages are kept, for example 604800s for 7 days."
  type        = string
  default     = "604800s"
}

variable "labels" {
  description = "Labels for cost tracking. Must include env, owner and project."
  type        = map(string)
}

variable "subscriber_members" {
  description = "Members that may pull from the subscription, e.g. serviceAccount:EMAIL."
  type        = list(string)
  default     = []
}

output "cluster_name" {
  description = "Cluster name, or null when the cluster is switched off."
  value       = var.enabled ? google_dataproc_cluster.this[0].name : null
}

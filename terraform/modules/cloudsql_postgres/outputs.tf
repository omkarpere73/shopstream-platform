output "instance_name" {
  description = "Instance name, or null when switched off."
  value       = one(google_sql_database_instance.this[*].name)
}

output "public_ip_address" {
  description = "Public IPv4 address, or null when switched off."
  value       = one(google_sql_database_instance.this[*].public_ip_address)
}

output "database_name" {
  description = "Database name. Read from the database resource, so anything using it waits for the database."
  value       = coalesce(one(google_sql_database.this[*].name), var.database_name)
}

output "admin_user" {
  description = "Admin user name."
  value       = var.admin_user
}

output "admin_password" {
  description = "Admin password, or null when switched off. Also stored in state."
  value       = one(random_password.admin[*].result)
  sensitive   = true
}

output "datastream_user" {
  description = "Datastream user name."
  value       = var.datastream_user
}

output "datastream_password" {
  description = "Datastream user password, or null when switched off. Read from the user resource, so anything using it waits for the user. Also stored in state."
  value       = one(google_sql_user.datastream[*].password)
  sensitive   = true
}

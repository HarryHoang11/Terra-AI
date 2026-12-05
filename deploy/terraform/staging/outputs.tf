output "cloud_run_service_name" {
  description = "Name of the provisioned Cloud Run service."
  value       = google_cloud_run_v2_service.api_service.name
}

output "cloud_run_service_uri" {
  description = "The HTTPS URI of the deployed Cloud Run staging service."
  value       = google_cloud_run_v2_service.api_service.uri
}

output "cloud_sql_instance_name" {
  description = "The database instance identifier."
  value       = google_sql_database_instance.staging_db.name
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL instance connection name for Cloud SQL Auth Proxy."
  value       = google_sql_database_instance.staging_db.connection_name
}

output "cloud_sql_private_ip" {
  description = "Internal RFC-1918 private IP address of the database."
  value       = google_sql_database_instance.staging_db.private_ip_address
}

output "staging_service_account_email" {
  description = "Email of the dedicated Cloud Run application service account."
  value       = google_service_account.staging_sa.email
}

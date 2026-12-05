locals {
  service_name = "terra-trace-staging"
  labels = {
    app         = "terra-trace"
    environment = var.environment
    cost_center = "rd-ai"
    managed_by  = "terraform"
    compliance  = "fda-21-cfr-part-11"
  }
}

# ------------------------------------------------------------------------------
# 1. Dedicated Service Account & Least-Privilege IAM
# ------------------------------------------------------------------------------
resource "google_service_account" "staging_sa" {
  account_id   = "terra-trace-staging-sa"
  display_name = "Terra Trace Staging Application Service Account"
  description  = "Least-privilege runtime account for Cloud Run staging containers."
}

# IAM: Secret Manager Accessor
resource "google_project_iam_member" "secret_accessor" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.staging_sa.email}"
}

# IAM: Cloud SQL Client (Connect via Auth Proxy or private IP)
resource "google_project_iam_member" "cloudsql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.staging_sa.email}"
}

# IAM: Cloud Logging
resource "google_project_iam_member" "log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.staging_sa.email}"
}

# ------------------------------------------------------------------------------
# 2. Secret Manager Declarations (Pointers only; secrets managed out-of-band)
# ------------------------------------------------------------------------------
resource "google_secret_manager_secret" "db_url" {
  secret_id = "terra-trace-staging-db-url"
  labels    = local.labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = "terra-trace-gemini-api-key"
  labels    = local.labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret" "staging_api_tokens" {
  secret_id = "terra-trace-staging-api-tokens"
  labels    = local.labels

  replication {
    auto {}
  }
}

# ------------------------------------------------------------------------------
# 3. Private VPC Peering & Cloud SQL Instance (Private IP & Immutability Protection)
# ------------------------------------------------------------------------------
data "google_compute_network" "default" {
  name = "default"
}

resource "google_compute_global_address" "private_ip_alloc" {
  name          = "terra-trace-staging-db-ip"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = data.google_compute_network.default.id
}

resource "google_service_networking_connection" "private_vpc_connection" {
  network                 = data.google_compute_network.default.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_ip_alloc.name]
}

resource "google_sql_database_instance" "staging_db" {
  name             = "terra-trace-staging-db"
  database_version = "POSTGRES_15" # Will target POSTGRES_18 once generally available in regional API
  region           = var.region

  deletion_protection = var.deletion_protection
  depends_on          = [google_service_networking_connection.private_vpc_connection]

  settings {
    tier              = var.db_tier
    availability_type = "ZONAL" # Single zone for staging cost containment; REGIONAL for production

    backup_configuration {
      enabled                        = true
      start_time                     = "03:00"
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = 14
        retention_unit   = "COUNT"
      }
    }

    ip_configuration {
      ipv4_enabled    = false # No public IP address; internal private IP only
      private_network = "projects/${var.project_id}/global/networks/default"
      require_ssl     = true
    }

    insights_config {
      query_insights_enabled  = true
      query_string_length     = 1024
      record_application_tags = true
    }

    user_labels = local.labels
  }
}

resource "google_sql_database" "terra_db" {
  name     = "terra_trace_staging"
  instance = google_sql_database_instance.staging_db.name
}

# ------------------------------------------------------------------------------
# 4. Cloud Run Staging Service (Bounded Concurrency & Hardened Probes)
# ------------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "api_service" {
  name     = local.service_name
  location = var.region
  labels   = local.labels

  depends_on = [
    google_project_iam_member.secret_accessor,
    google_project_iam_member.cloudsql_client,
    google_project_iam_member.log_writer,
    google_sql_database.terra_db,
  ]

  template {
    service_account = google_service_account.staging_sa.email

    scaling {
      min_instance_count = var.min_scale
      max_instance_count = var.max_scale
    }

    containers {
      image = var.container_image

      resources {
        limits = {
          cpu    = "2000m"
          memory = "2Gi"
        }
      }

      env {
        name  = "ENVIRONMENT"
        value = var.environment
      }
      env {
        name  = "DB_POOL_MIN"
        value = "2"
      }
      env {
        name  = "DB_POOL_MAX"
        value = "5" # Optimized connection budget (20 per container instance)
      }
      env {
        name  = "DB_POOL_TIMEOUT"
        value = "5.0"
      }

      # Secrets injected securely from Secret Manager
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.db_url.secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.gemini_api_key.secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "STAGING_API_KEYS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.staging_api_tokens.secret_id
            version = "latest"
          }
        }
      }

      startup_probe {
        initial_delay_seconds = 5
        timeout_seconds       = 3
        period_seconds        = 10
        failure_threshold     = 6
        http_get {
          path = "/health/live"
          port = 8080
        }
      }

      liveness_probe {
        timeout_seconds = 3
        period_seconds  = 15
        http_get {
          path = "/health/live"
          port = 8080
        }
      }

      readiness_probe {
        timeout_seconds = 5
        period_seconds  = 10
        http_get {
          path = "/health/ready"
          port = 8080
        }
      }
    }

    vpc_access {
      connector = "projects/${var.project_id}/locations/${var.region}/connectors/terra-staging-vpc-conn"
      egress    = "PRIVATE_RANGES_ONLY"
    }
  }
}

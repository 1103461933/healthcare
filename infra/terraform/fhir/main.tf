
terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Enable Google Cloud Healthcare API
resource "google_project_service" "healthcare_api" {
  project = var.project_id
  service = "healthcare.googleapis.com"

  disable_on_destroy = false
}

# Healthcare Dataset
resource "google_healthcare_dataset" "healthcare_dataset" {
  name      = var.dataset_id
  location  = var.region
  time_zone = "UTC"

  depends_on = [
    google_project_service.healthcare_api
  ]
}

# FHIR R4 Store
resource "google_healthcare_fhir_store" "clinical_fhir" {
  name    = var.fhir_store_id
  dataset = google_healthcare_dataset.healthcare_dataset.id
  version = "R4"

  # Require referenced resources to exist.
  disable_referential_integrity = false

  # Keep historical versions of updated resources.
  disable_resource_versioning = false

  # Server-generated resource IDs.
  enable_update_create = false

  labels = {
    environment = "dev"
    project     = "healthcare-ai-platform"
    managed_by  = "terraform"
  }
}


output "healthcare_dataset_id" {
  description = "Healthcare Dataset resource ID"
  value       = google_healthcare_dataset.healthcare_dataset.id
}

output "fhir_store_id" {
  description = "FHIR Store resource ID"
  value       = google_healthcare_fhir_store.clinical_fhir.id
}

output "fhir_base_url" {
  description = "FHIR REST API base URL"
  value       = "https://healthcare.googleapis.com/v1/projects/${var.project_id}/locations/${var.region}/datasets/${var.dataset_id}/fhirStores/${var.fhir_store_id}/fhir"
}

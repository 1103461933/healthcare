
variable "project_id" {
  description = "Google Cloud project ID"
  type        = string
}

variable "region" {
  description = "Healthcare Dataset region"
  type        = string
  default     = "us-central1"
}

variable "dataset_id" {
  description = "Healthcare Dataset ID"
  type        = string
  default     = "healthcare-ai-dataset"
}

variable "fhir_store_id" {
  description = "FHIR R4 Store ID"
  type        = string
  default     = "clinical-fhir-r4"
}

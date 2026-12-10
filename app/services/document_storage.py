
import hashlib
import re
from pathlib import PurePath

from google.api_core.exceptions import PreconditionFailed
from google.cloud import storage

from app.config import settings


class DocumentStorageError(RuntimeError):
    """Raised when a clinical document cannot be stored in GCS."""


def _safe_path_segment(value: str) -> str:
    """Restrict user-provided values to safe GCS object path segments."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", value.strip())

    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Invalid document storage path segment.")

    return cleaned[:128]


def store_original_document(
    *,
    patient_reference: str,
    document_id: str,
    filename: str,
    content: bytes,
    content_type: str,
    document_type: str,
) -> dict:
    """Store the original document in a private GCS bucket."""

    if not settings.google_cloud_project:
        raise DocumentStorageError("Google Cloud project is not configured.")

    if not settings.gcs_documents_bucket:
        raise DocumentStorageError("GCS documents bucket is not configured.")

    if not content:
        raise ValueError("Cannot store an empty document.")

    safe_patient = _safe_path_segment(patient_reference)
    safe_document = _safe_path_segment(document_id)

    # Discard any directory components supplied in the uploaded filename.
    safe_filename = PurePath(filename.replace("\\", "/")).name
    safe_filename = _safe_path_segment(safe_filename)

    object_name = (
        f"patients/{safe_patient}/documents/"
        f"{safe_document}/{safe_filename}"
    )

    sha256 = hashlib.sha256(content).hexdigest()

    try:
        client = storage.Client(project=settings.google_cloud_project)
        bucket = client.bucket(settings.gcs_documents_bucket)
        blob = bucket.blob(object_name)

        blob.metadata = {
            "patient_reference": safe_patient,
            "document_id": safe_document,
            "document_type": _safe_path_segment(document_type),
            "original_filename": safe_filename,
            "sha256": sha256,
        }

        try:
            # Prevent accidental overwriting of an existing original.
            blob.upload_from_string(
                content,
                content_type=content_type,
                if_generation_match=0,
            )
        except PreconditionFailed:
            # Allow an identical retry, but never replace different content.
            existing = bucket.get_blob(object_name)

            if existing is None:
                raise DocumentStorageError(
                    "The existing GCS object could not be verified."
                )

            existing.reload()

            if not existing.metadata or existing.metadata.get("sha256") != sha256:
                raise DocumentStorageError(
                    "A different document already exists with this document ID."
                )

            blob = existing

        return {
            "storage_uri": f"gs://{settings.gcs_documents_bucket}/{object_name}",
            "storage_object": object_name,
            "sha256": sha256,
        }

    except DocumentStorageError:
        raise
    except Exception as exc:
        raise DocumentStorageError(
            "The original document could not be stored in Google Cloud Storage."
        ) from exc

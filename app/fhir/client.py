import asyncio
from urllib.parse import unquote, urlsplit

import google.auth
from google.auth.transport.requests import Request
import httpx

from app.config import settings


FHIR_IDENTIFIER_SYSTEM = (
    "https://healthcare-ai-platform.dev/patient-id"
)

GOOGLE_CLOUD_SCOPE = (
    "https://www.googleapis.com/auth/cloud-platform"
)


async def _resolve_created_resource(
    response: httpx.Response,
    resource_type: str,
    client: httpx.AsyncClient,
    base_url: str,
    headers: dict,
    if_none_exist: str | None = None,
) -> dict:
    """
    Resolve a FHIR resource returned by a create operation.

    FHIR servers may return the created resource in the response body,
    or return an empty body with a Location header.
    """

    response.raise_for_status()

    # Case 1: The server returned a response body.
    if response.content:
        try:
            result = response.json()

            if result.get("resourceType") == resource_type:
                return result

            # Some servers may return a Bundle.
            if result.get("resourceType") == "Bundle":
                for entry in result.get("entry", []):
                    resource = entry.get("resource", {})

                    if resource.get("resourceType") == resource_type:
                        return resource

            return result

        except ValueError as exc:
            raise RuntimeError(
                "FHIR server returned a non-JSON response "
                f"after creating {resource_type}. "
                f"HTTP status: {response.status_code}. "
                f"Response body: {response.text[:500]}"
            ) from exc

    # Case 2: The server returned an empty body.
    # Try to recover the resource ID from Location.
    location = (
        response.headers.get("Location")
        or response.headers.get("Content-Location")
    )

    if location:
        path_segments = [
            segment
            for segment in urlsplit(location).path.split("/")
            if segment
        ]

        try:
            resource_index = path_segments.index(resource_type)
            resource_id = path_segments[resource_index + 1]

            if resource_id == "_history":
                resource_id = None

        except (ValueError, IndexError):
            resource_id = None

        if resource_id:
            get_response = await client.get(
                f"{base_url}/{resource_type}/{resource_id}",
                headers=headers,
            )

            get_response.raise_for_status()
            return get_response.json()

    # Case 3: No Location header.
    # If conditional create was used, search by its identifier.
    if if_none_exist:
        parameter, separator, value = if_none_exist.partition("=")

        if separator and parameter == "identifier" and value:
            search_value = unquote(value)

            search_response = await client.get(
                f"{base_url}/{resource_type}",
                params={
                    "identifier": search_value,
                },
                headers=headers,
            )

            search_response.raise_for_status()
            bundle = search_response.json()

            for entry in bundle.get("entry", []):
                resource = entry.get("resource", {})

                if resource.get("resourceType") == resource_type:
                    return resource

    raise RuntimeError(
        f"{resource_type} creation returned HTTP "
        f"{response.status_code}, but the response contained "
        "no resource body and the resource could not be recovered. "
        f"Location: {location or 'Not provided'}. "
        f"Headers: {dict(response.headers)}"
    )


class HAPIFHIRClient:
    """FHIR client for the local HAPI FHIR server."""

    def __init__(self, base_url: str | None = None):
        self.base_url = (
            base_url or settings.hapi_fhir_base_url
        ).rstrip("/")
        self.timeout = 30.0

    async def find_patient(
        self,
        patient_reference: str,
    ) -> dict | None:

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/Patient",
                params={
                    "identifier": (
                        f"{FHIR_IDENTIFIER_SYSTEM}|"
                        f"{patient_reference}"
                    )
                },
                headers={
                    "Accept": "application/fhir+json"
                },
            )

            response.raise_for_status()
            bundle = response.json()

        for entry in bundle.get("entry", []):
            resource = entry.get("resource", {})

            if resource.get("resourceType") == "Patient":
                return resource

        return None

    async def search_patient_resources(
        self,
        resource_type: str,
        patient_id: str,
        count: int = 100,
    ) -> list[dict]:
        """Search an allowlisted FHIR resource type for one patient."""

        allowed = {
            "Condition",
            "MedicationStatement",
            "AllergyIntolerance",
            "Observation",
        }

        if resource_type not in allowed:
            raise ValueError("Unsupported FHIR resource type.")

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/{resource_type}",
                params={
                    "patient": f"Patient/{patient_id}",
                    "_count": min(count, 100),
                },
                headers={
                    "Accept": "application/fhir+json"
                },
            )

            response.raise_for_status()
            bundle = response.json()

        return [
            entry.get("resource", {})
            for entry in bundle.get("entry", [])
            if entry.get("resource", {}).get("resourceType")
            == resource_type
        ]

    async def create_resource(
        self,
        resource: dict,
        if_none_exist: str | None = None,
    ) -> dict:

        resource_type = resource.get("resourceType")

        if not resource_type:
            raise ValueError(
                "FHIR resourceType is required."
            )

        headers = {
            "Accept": "application/fhir+json",
            "Content-Type": "application/fhir+json",
        }

        if if_none_exist:
            headers["If-None-Exist"] = if_none_exist

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.post(
                f"{self.base_url}/{resource_type}",
                json=resource,
                headers=headers,
            )

            print("\n--- FHIR CREATE RESPONSE ---")
            print("Status:", response.status_code)
            print("Location:", response.headers.get("Location"))
            print("Body:", response.text[:1000])
            print("----------------------------\n")

            return await _resolve_created_resource(
                response=response,
                resource_type=resource_type,
                client=client,
                base_url=self.base_url,
                headers=headers,
                if_none_exist=if_none_exist,
            )

    async def get_resource(
        self,
        resource_type: str,
        resource_id: str,
    ) -> dict:

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/{resource_type}/{resource_id}",
                headers={
                    "Accept": "application/fhir+json"
                },
            )

            response.raise_for_status()
            return response.json()


class GoogleCloudFHIRClient:
    """FHIR R4 client for Google Cloud Healthcare API."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
    ):

        if not base_url:
            raise ValueError(
                "Google Cloud FHIR base URL is required."
            )

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        self.credentials, self.project_id = (
            google.auth.default(
                scopes=[GOOGLE_CLOUD_SCOPE]
            )
        )

    async def _get_access_token(self) -> str:

        if not self.credentials.valid:
            await asyncio.to_thread(
                self.credentials.refresh,
                Request(),
            )

        if not self.credentials.token:
            raise RuntimeError(
                "Could not obtain Google Cloud access token."
            )

        return self.credentials.token

    async def _headers(self) -> dict:

        token = await self._get_access_token()

        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/fhir+json",
            "Content-Type": "application/fhir+json",
        }

    async def find_patient(
        self,
        patient_reference: str,
    ) -> dict | None:

        headers = await self._headers()

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/Patient",
                params={
                    "identifier": (
                        f"{FHIR_IDENTIFIER_SYSTEM}|"
                        f"{patient_reference}"
                    )
                },
                headers=headers,
            )

            response.raise_for_status()
            bundle = response.json()

        for entry in bundle.get("entry", []):
            resource = entry.get("resource", {})

            if resource.get("resourceType") == "Patient":
                return resource

        return None

    async def search_patient_resources(
        self,
        resource_type: str,
        patient_id: str,
        count: int = 100,
    ) -> list[dict]:
        """Search an allowlisted FHIR resource type for one patient."""

        allowed = {
            "Condition",
            "MedicationStatement",
            "AllergyIntolerance",
            "Observation",
        }

        if resource_type not in allowed:
            raise ValueError("Unsupported FHIR resource type.")

        headers = await self._headers()

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/{resource_type}",
                params={
                    "patient": f"Patient/{patient_id}",
                    "_count": min(count, 100),
                },
                headers=headers,
            )

            response.raise_for_status()
            bundle = response.json()

        return [
            entry.get("resource", {})
            for entry in bundle.get("entry", [])
            if entry.get("resource", {}).get("resourceType")
            == resource_type
        ]

    async def create_resource(
        self,
        resource: dict,
        if_none_exist: str | None = None,
    ) -> dict:

        resource_type = resource.get("resourceType")

        if not resource_type:
            raise ValueError(
                "FHIR resourceType is required."
            )

        headers = await self._headers()

        if if_none_exist:
            headers["If-None-Exist"] = if_none_exist

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.post(
                f"{self.base_url}/{resource_type}",
                json=resource,
                headers=headers,
            )

            return await _resolve_created_resource(
                response=response,
                resource_type=resource_type,
                client=client,
                base_url=self.base_url,
                headers=headers,
                if_none_exist=if_none_exist,
            )

    async def get_resource(
        self,
        resource_type: str,
        resource_id: str,
    ) -> dict:

        headers = await self._headers()

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            response = await client.get(
                f"{self.base_url}/{resource_type}/{resource_id}",
                headers=headers,
            )

            response.raise_for_status()
            return response.json()
"""Small async client for the public ClinicalTrials.gov API v2."""
from __future__ import annotations

from typing import Any

import httpx

BASE_URL = "https://clinicaltrials.gov/api/v2"
FIELDS = ",".join([
    "NCTId", "BriefTitle", "OfficialTitle", "OverallStatus", "BriefSummary",
    "StudyType", "Phase", "Condition", "InterventionName", "LeadSponsorName",
    "EligibilityModule", "LocationFacility", "LocationCity", "LocationState",
    "LocationCountry", "StudyFirstPostDate", "LastUpdatePostDate",
])


class ClinicalTrialsAPIError(RuntimeError):
    pass


class ClinicalTrialsClient:
    def __init__(self, *, timeout: float = 20.0):
        self.timeout = timeout

    async def search(
        self,
        *,
        condition: str,
        intervention: str | None = None,
        location: str | None = None,
        status: str | None = "RECRUITING",
        page_size: int = 10,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "query.cond": condition,
            "format": "json",
            "pageSize": page_size,
            "countTotal": "true",
            "fields": FIELDS,
        }
        if intervention:
            params["query.intr"] = intervention
        if location:
            params["query.locn"] = location
        if status:
            params["filter.overallStatus"] = status
        if page_token:
            params["pageToken"] = page_token
        return await self._get("/studies", params=params)

    async def get_study(self, nct_id: str) -> dict[str, Any]:
        normalized = nct_id.strip().upper()
        if not normalized.startswith("NCT") or not normalized[3:].isdigit():
            raise ValueError("nct_id must use the NCT######## format.")
        return await self._get(f"/studies/{normalized}", params={"format": "json"})

    async def _get(self, path: str, *, params: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                base_url=BASE_URL,
                timeout=self.timeout,
                headers={"Accept": "application/json", "User-Agent": "healthcare-ai-platform-poc/0.1"},
            ) as client:
                response = await client.get(path, params=params)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ClinicalTrialsAPIError("ClinicalTrials.gov returned an unexpected response.")
                return payload
        except httpx.HTTPStatusError as exc:
            raise ClinicalTrialsAPIError(
                f"ClinicalTrials.gov returned HTTP {exc.response.status_code}."
            ) from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise ClinicalTrialsAPIError("ClinicalTrials.gov is temporarily unreachable.") from exc
        except ValueError as exc:
            raise ClinicalTrialsAPIError("ClinicalTrials.gov returned invalid JSON.") from exc

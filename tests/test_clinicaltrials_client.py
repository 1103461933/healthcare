import pytest
from app.trials.clinicaltrials_client import ClinicalTrialsClient
from app.schemas.clinical_trials import ClinicalTrialsSearchRequest


def test_search_request_defaults_and_validation():
    request = ClinicalTrialsSearchRequest(condition=" Type 2 diabetes ")
    assert request.condition == "Type 2 diabetes"
    assert request.status == "RECRUITING"
    assert request.page_size == 10


def test_search_request_rejects_unknown_status():
    with pytest.raises(ValueError):
        ClinicalTrialsSearchRequest(condition="diabetes", status="OPEN")


def test_nct_id_validation_before_network_call():
    client = ClinicalTrialsClient()
    with pytest.raises(ValueError):
        # validation is synchronous before the first await/network operation
        import asyncio
        asyncio.run(client.get_study("12345"))

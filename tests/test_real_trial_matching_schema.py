import pytest
from pydantic import ValidationError

from app.schemas.real_trial_matching import RealClinicalTrialMatchRequest


def test_real_trial_match_request_normalizes_nct_id():
    request = RealClinicalTrialMatchRequest(
        patient_reference=" PAT-SYN-005 ",
        nct_id="nct07868939",
    )
    assert request.patient_reference == "PAT-SYN-005"
    assert request.nct_id == "NCT07868939"


def test_real_trial_match_request_rejects_invalid_nct_id():
    with pytest.raises(ValidationError):
        RealClinicalTrialMatchRequest(
            patient_reference="PAT-SYN-005",
            nct_id="NCT123",
        )

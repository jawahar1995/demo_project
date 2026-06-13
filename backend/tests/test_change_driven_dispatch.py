import pytest
from runner.dispatcher import (
    _case_bearer_headers,
    _case_storage_state,
    _execution_progress_inc,
)

# Mark all tests in this module as unit tests
pytestmark = pytest.mark.unit

@pytest.mark.parametrize("case, ambient, expected", [
    # Positive: Public page by semantic role (lowercase)
    ({"semantic_role": "landing"}, {"cookies": []}, None),
    ({"semantic_role": "signup"}, {"cookies": []}, None),
    ({"semantic_role": "register"}, {"cookies": []}, None),
    ({"semantic_role": "marketing"}, {"cookies": []}, None),
    ({"semantic_role": "entry"}, {"cookies": []}, None),
    
    # Positive: Public page by produces property (lowercase)
    ({"produces": ["signup_email"]}, {"cookies": []}, None),
    ({"produces": ["signup_password"]}, {"cookies": []}, None),
    ({"produces": ["signup_email", "some_other_var"]}, {"cookies": []}, None),
    
    # Positive: Auth-dependent page (should return ambient state)
    ({"semantic_role": "dashboard"}, {"cookies": [{"name": "gl_session"}]}, {"cookies": [{"name": "gl_session"}]}),
    ({"semantic_role": "settings"}, {"cookies": [{"name": "gl_session"}]}, {"cookies": [{"name": "gl_session"}]}),
    ({"produces": ["project_id"]}, {"cookies": [{"name": "gl_session"}]}, {"cookies": [{"name": "gl_session"}]}),
    
    # Negative: Case-insensitivity checks for roles and produces
    ({"semantic_role": "LANDING"}, {"cookies": []}, None),
    ({"semantic_role": "Signup"}, {"cookies": []}, None),
    ({"produces": ["SIGNUP_EMAIL"]}, {"cookies": []}, None),
    ({"produces": ["Signup_Password"]}, {"cookies": []}, None),
    
    # Negative: Missing fields handling (should not crash and should return ambient state)
    ({}, {"cookies": [{"name": "gl_session"}]}, {"cookies": [{"name": "gl_session"}]}),
    ({"semantic_role": None, "produces": None}, {"cookies": [{"name": "gl_session"}]}, {"cookies": [{"name": "gl_session"}]}),
])
def test_case_storage_state_auth_gating(case, ambient, expected):
    assert _case_storage_state(case, ambient) == expected


@pytest.mark.parametrize("case, ambient, expected", [
    # Positive: Public page by semantic role
    ({"semantic_role": "landing"}, {"Authorization": "Bearer tok"}, None),
    ({"semantic_role": "signup"}, {"Authorization": "Bearer tok"}, None),
    
    # Positive: Public page by produces property
    ({"produces": ["signup_email"]}, {"Authorization": "Bearer tok"}, None),
    
    # Positive: Auth-dependent page
    ({"semantic_role": "dashboard"}, {"Authorization": "Bearer tok"}, {"Authorization": "Bearer tok"}),
    
    # Negative: Case insensitivity
    ({"semantic_role": "REGISTER"}, {"Authorization": "Bearer tok"}, None),
    ({"produces": ["SIGNUP_PASSWORD"]}, {"Authorization": "Bearer tok"}, None),
    
    # Negative: Missing fields
    ({}, {"Authorization": "Bearer tok"}, {"Authorization": "Bearer tok"}),
])
def test_case_bearer_headers_auth_gating(case, ambient, expected):
    assert _case_bearer_headers(case, ambient) == expected


@pytest.mark.parametrize(
    "status, expected",
    [
        ("passed", {"completed_cases": 1, "passed": 1}),
        ("failed", {"completed_cases": 1, "failed": 1}),
        ("skipped", {"completed_cases": 1, "skipped": 1}),
        ("aborted", {"completed_cases": 1, "aborted": 1}),
        ("running", {"completed_cases": 1}),
    ],
)
def test_execution_progress_inc_updates_live_outcome_counters(status, expected):
    assert _execution_progress_inc(status) == expected

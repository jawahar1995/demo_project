"""Pydantic models for request/response validation.

Extracted from server.py to improve code organization and maintainability.
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, EmailStr


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: Optional[str] = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ProjectIn(BaseModel):
    name: str
    description: Optional[str] = ""
    url: str
    tech_stack: Optional[str] = ""
    auth_creds: Optional[str] = ""
    notes: Optional[str] = ""
    test_data_hints: Optional[str] = ""
    github_repo: Optional[str] = ""
    github_token: Optional[str] = ""
    webhook_secret: Optional[str] = ""
    preview_url_template: Optional[str] = ""
    schedule: Optional[str] = "off"
    self_heal_enabled: Optional[bool] = True
    self_heal_retry_budget: Optional[int] = Field(default=1, ge=1, le=5)
    pr_plan_id: Optional[str] = None
    notify_enabled: Optional[bool] = False
    notify_webhook_url: Optional[str] = ""
    notify_threshold: Optional[int] = Field(default=5, ge=1, le=500)
    notify_routes: Optional[List[Dict[str, Any]]] = []
    digest_frequency: Optional[str] = "off"
    digest_recipients: Optional[str] = ""
    auth_type: Optional[str] = "none"
    auth_login_url: Optional[str] = ""
    auth_username: Optional[str] = ""
    auth_password: Optional[str] = ""
    auth_username_selector: Optional[str] = ""
    auth_password_selector: Optional[str] = ""
    auth_submit_selector: Optional[str] = ""
    auth_success_indicator: Optional[str] = ""
    auth_bearer_token: Optional[str] = ""
    auth_bearer_header: Optional[str] = "Authorization"
    branch_rules: Optional[List[Dict[str, Any]]] = []
    env_vars: Optional[List[Dict[str, Any]]] = []
    auto_discovery_signup: Optional[bool] = True
    browser_engine: Optional[str] = "chromium"
    parallelism: Optional[int] = Field(default=1, ge=1, le=16)
    openrouter_api_key: Optional[str] = ""
    model: Optional[str] = ""
    vision_model: Optional[str] = ""
    dev_signup_bypass_url: Optional[str] = ""
    pause_for_review_before_cases: Optional[bool] = False
    template_id: Optional[str] = None
    # v1.1.0 — change-driven testing on push webhooks: analyze the
    # incremental diff of each commit, optionally append targeted
    # cases, and run on the branch-matched environment.
    commit_testing_enabled: Optional[bool] = False
    commit_testing_update_plan: Optional[bool] = True
    # v1.9.1 — branch-scoped commit testing: only process commits on this branch.
    # Leave blank to watch all branches.
    watch_branch: Optional[str] = ""


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    url: Optional[str] = None
    tech_stack: Optional[str] = None
    auth_creds: Optional[str] = None
    notes: Optional[str] = None
    test_data_hints: Optional[str] = None
    github_repo: Optional[str] = None
    github_token: Optional[str] = None
    webhook_secret: Optional[str] = None
    preview_url_template: Optional[str] = None
    schedule: Optional[str] = None
    self_heal_enabled: Optional[bool] = None
    self_heal_retry_budget: Optional[int] = Field(default=None, ge=1, le=5)
    pr_plan_id: Optional[str] = None
    notify_enabled: Optional[bool] = None
    notify_webhook_url: Optional[str] = None
    notify_threshold: Optional[int] = Field(default=None, ge=1, le=500)
    digest_frequency: Optional[str] = None
    digest_recipients: Optional[str] = None
    auth_type: Optional[str] = None
    auth_login_url: Optional[str] = None
    auth_username: Optional[str] = None
    auth_password: Optional[str] = None
    auth_username_selector: Optional[str] = None
    auth_password_selector: Optional[str] = None
    auth_submit_selector: Optional[str] = None
    auth_success_indicator: Optional[str] = None
    auth_bearer_token: Optional[str] = None
    auth_bearer_header: Optional[str] = None
    branch_rules: Optional[List[Dict[str, Any]]] = None
    notify_routes: Optional[List[Dict[str, Any]]] = None
    env_vars: Optional[List[Dict[str, Any]]] = None
    auto_discovery_signup: Optional[bool] = None
    browser_engine: Optional[str] = None
    parallelism: Optional[int] = Field(default=None, ge=1, le=16)
    openrouter_api_key: Optional[str] = None
    model: Optional[str] = None
    vision_model: Optional[str] = None
    dev_signup_bypass_url: Optional[str] = None
    pause_for_review_before_cases: Optional[bool] = None
    commit_testing_enabled: Optional[bool] = None
    commit_testing_update_plan: Optional[bool] = None
    # v1.9.1 — branch-scoped commit testing
    watch_branch: Optional[str] = None


class SettingsIn(BaseModel):
    openrouter_api_key: Optional[str] = None
    model: Optional[str] = None
    # Model used for image-bearing calls (failure-screenshot heal,
    # change analysis). Empty = auto (main model if vision-capable,
    # else DEFAULT_VISION_MODEL).
    vision_model: Optional[str] = None
    resend_api_key: Optional[str] = None
    digest_from_email: Optional[str] = None
    digest_global_enabled: Optional[bool] = None
    digest_global_frequency: Optional[str] = None
    digest_global_recipients: Optional[str] = None


class TestCasePatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[str] = None
    steps: Optional[List[Dict[str, Any]]] = None
    tags: Optional[List[str]] = None
    datasets: Optional[List[Dict[str, Any]]] = None
    # References into project.datasets by name — the dispatcher already
    # expands these (one runtime case per row); the field just wasn't
    # writable through the API until now.
    dataset_refs: Optional[List[str]] = None
    # Which environment credential role this case should authenticate
    # as (matches environment.credentials[].role; falls back to "user").
    credential_role: Optional[str] = None
    intent_md: Optional[str] = None
    serial: Optional[bool] = None
    order: Optional[int] = None
    depends_on: Optional[List[str]] = None
    produces: Optional[List[str]] = None
    consumes: Optional[List[str]] = None
    _device: Optional[str] = None


class ModulePatch(BaseModel):
    """Phase C (v1.41) — Inspector-driven edits for a module entry."""
    name: Optional[str] = None
    description: Optional[str] = None
    description_md: Optional[str] = None
    icon: Optional[str] = None
    order: Optional[int] = None
    color: Optional[str] = None


class GroupPatch(BaseModel):
    """Phase C (v1.41) — Inspector-driven edits for a group entry."""
    name: Optional[str] = None
    description: Optional[str] = None
    description_md: Optional[str] = None
    tags: Optional[List[str]] = None
    order: Optional[int] = None


class CaseMoveBody(BaseModel):
    """Phase C — drag-and-drop payload. Move a case to (potentially)
    another module/group and place it at `order` (0-indexed)."""
    target_module_id: str
    target_group_id: str
    order: int = 0


class GroupMoveBody(BaseModel):
    """Phase C — reorder a group within its module OR move it to another."""
    target_module_id: str
    order: int = 0


class ModuleMoveBody(BaseModel):
    """Phase C — reorder a module within its plan."""
    order: int = 0


class TestCaseRegenerate(BaseModel):
    instruction: Optional[str] = ""
    failure_context: Optional[Dict[str, Any]] = None
    dry_run: Optional[bool] = False


class TestCaseApply(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[str] = None
    steps: List[Dict[str, Any]]


class ClusterFix(BaseModel):
    case_ids: List[str]
    instruction: Optional[str] = ""


class DiscoverIn(BaseModel):
    extra_context: Optional[str] = ""
    plan_id: Optional[str] = None
    env_id: Optional[str] = None


class EnvironmentIn(BaseModel):
    name: str
    url: str
    auth_type: Optional[str] = "form"
    auth_login_url: Optional[str] = ""
    auth_username: Optional[str] = ""
    auth_password: Optional[str] = ""
    auth_username_selector: Optional[str] = ""
    auth_password_selector: Optional[str] = ""
    auth_submit_selector: Optional[str] = ""
    auth_success_indicator: Optional[str] = ""
    auth_bearer_token: Optional[str] = ""
    auth_bearer_header: Optional[str] = "Authorization"
    credentials: Optional[List[Dict[str, Any]]] = []
    env_vars: Optional[List[Dict[str, Any]]] = []


class EnvironmentUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    auth_type: Optional[str] = None
    auth_login_url: Optional[str] = None
    auth_username: Optional[str] = None
    auth_password: Optional[str] = None
    auth_username_selector: Optional[str] = None
    auth_password_selector: Optional[str] = None
    auth_submit_selector: Optional[str] = None
    auth_success_indicator: Optional[str] = None
    auth_bearer_token: Optional[str] = None
    auth_bearer_header: Optional[str] = None
    credentials: Optional[List[Dict[str, Any]]] = None
    env_vars: Optional[List[Dict[str, Any]]] = None


class PlanCreate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = ""
    ai_generate: Optional[bool] = False
    group_ids: Optional[List[str]] = None
    case_ids: Optional[List[str]] = None


class PlanUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    modules: Optional[List[Dict[str, Any]]] = None


class ExecutionStart(BaseModel):
    plan_id: Optional[str] = None
    case_ids: Optional[List[str]] = None
    group_ids: Optional[List[str]] = None
    module_ids: Optional[List[str]] = None
    env_id: Optional[str] = None
    # v1.1.0 — which environment.credentials[].role to authenticate as
    # for this run (falls back to "user", then legacy env/project auth).
    credential_role: Optional[str] = None
    parallelism: Optional[int] = Field(default=None, ge=1, le=16)
    browser_engines: Optional[List[str]] = None
    module_types: Optional[List[str]] = None  # ["browser"] | ["api_collection"] | ["browser","api_collection"]
    device: Optional[str] = None


class EnvVarsReplace(BaseModel):
    env_vars: List[Dict[str, Any]] = Field(default_factory=list)


class DatasetsReplace(BaseModel):
    datasets: List[Dict[str, Any]] = Field(default_factory=list)


class ApplyCaptureSuggestionsIn(BaseModel):
    suggestions: List[dict]


class GeneratePlanResume(BaseModel):
    areas: List[Dict[str, Any]] = Field(default_factory=list)


class IssueTrackerConfigIn(BaseModel):
    """Phase D — payload for POST/PATCH the project's issue-tracker config."""
    provider: Optional[str] = None
    base_url: Optional[str] = None
    email: Optional[str] = None
    token: Optional[str] = None
    project_key: Optional[str] = None
    team_id: Optional[str] = None
    auto_create_on: Optional[List[str]] = None
    auto_close_on_stable_run: Optional[bool] = None
    priority_map: Optional[Dict[str, str]] = None
    webhook_secret: Optional[str] = None
    rerun_on_ticket_close: Optional[bool] = None


class TeamsMonitorConfigIn(BaseModel):
    """Payload for POST/PATCH the project's Microsoft Teams monitor config."""
    enabled: Optional[bool] = False
    tenant_id: Optional[str] = ""
    client_id: Optional[str] = ""
    client_secret: Optional[str] = ""
    team_id: Optional[str] = ""
    channel_id: Optional[str] = ""
    interval_seconds: Optional[int] = Field(default=60, ge=10, le=3600)



class ExecutionBulkDelete(BaseModel):
    execution_ids: List[str] = Field(default_factory=list)


class ExecutionBulkArchive(BaseModel):
    execution_ids: List[str] = Field(default_factory=list)
    archived: bool = True


class UserPrefsIn(BaseModel):
    favorites: Optional[List[str]] = None
    # Phase 8 — onboarding wizard state. `onboarded_at` is ISO-8601;
    # set once when the user completes (or skips) the wizard.
    # `onboarding_runs_used` is the free-run counter — capped at 1
    # server-side in `routes/onboarding.py` to prevent abuse.
    onboarded_at: Optional[str] = None
    onboarding_runs_used: Optional[int] = None

"""Issue-tracker provider abstraction + concrete Jira / Linear backends.

Public surface re-exported from this package:
    IssueTrackerProvider   — abstract base
    JiraProvider           — Atlassian REST API v3 (Cloud only)
    LinearProvider         — Linear GraphQL API
    resolve_provider(cfg)  — factory: dict-config → provider instance

The runner hooks in `service.py` are imported by `runner.dispatcher` after
each `case_finished` event to trigger auto-create / auto-close flows.
"""
from .base import IssueTrackerProvider, IntegrationError  # noqa: F401
from .jira import JiraProvider  # noqa: F401
from .linear import LinearProvider  # noqa: F401


def resolve_provider(cfg: dict):
    """Factory: turn a stored issue-tracker config (with token already
    decrypted by the caller) into an IssueTrackerProvider instance.
    Returns None if the project has no provider configured.
    """
    if not cfg:
        return None
    p = (cfg.get("provider") or "").lower()
    if p == "jira":
        return JiraProvider(
            base_url=cfg.get("base_url") or "",
            email=cfg.get("email") or "",
            token=cfg.get("token") or "",
            project_key=cfg.get("project_key") or "",
        )
    if p == "linear":
        return LinearProvider(
            token=cfg.get("token") or "",
            team_id=cfg.get("team_id") or "",
        )
    return None

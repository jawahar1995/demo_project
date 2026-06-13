"""Phase D — IssueTrackerProvider abstract base + retry helper."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("greenlight.integrations.issue_tracker")


class IntegrationError(Exception):
    """Raised by any provider when the remote refuses our call.

    Attributes:
        status: HTTP status of the failing call (or 0 for transport error)
        body:   short text snippet for the error log
        retriable: True for 5xx / connection issues, False for 4xx
    """

    def __init__(self, status: int, body: str, *, retriable: bool = False):
        super().__init__(f"{status}: {body[:200]}")
        self.status = status
        self.body = body
        self.retriable = retriable


async def with_retry(
    func,
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    cap_delay: float = 4.0,
):
    """Exponential backoff for IntegrationError(retriable=True).
    4xx (auth, validation) are NOT retried — the caller fixes those."""
    last: Optional[BaseException] = None
    for i in range(attempts):
        try:
            return await func()
        except IntegrationError as e:
            last = e
            if not e.retriable or i == attempts - 1:
                raise
            await asyncio.sleep(min(cap_delay, base_delay * (2 ** i)))
        except (httpx.TransportError, httpx.TimeoutException) as e:
            last = e
            if i == attempts - 1:
                raise IntegrationError(0, f"Transport: {e!r}", retriable=False) from e
            await asyncio.sleep(min(cap_delay, base_delay * (2 ** i)))
    if last:
        raise last  # type: ignore[misc]


class IssueTrackerProvider:
    """Base contract every concrete provider must satisfy."""

    name: str = "base"

    async def verify_credentials(self) -> Dict[str, Any]:
        """Return {"ok": True, "workspace": ...} or raise IntegrationError."""
        raise NotImplementedError

    async def list_projects_or_teams(self) -> list[Dict[str, Any]]:
        """For Jira: list project keys; for Linear: list team IDs.
        Used by the Settings UI to populate the dropdown after the
        token is verified."""
        raise NotImplementedError

    async def create_issue(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Create a ticket. Return {id, key, url}."""
        raise NotImplementedError

    async def add_comment(self, issue_id: str, body: str) -> Dict[str, Any]:
        """Append a comment. Return {id} or {ok:True}."""
        raise NotImplementedError

    async def transition_issue(self, issue_id: str, target: str) -> Dict[str, Any]:
        """Transition to `target` status (provider-specific name).
        Returns {ok:True} or raises."""
        raise NotImplementedError

    async def get_issue(self, issue_id: str) -> Dict[str, Any]:
        raise NotImplementedError

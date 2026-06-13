"""Phase D — Linear GraphQL provider.

Auth: `Authorization: <api_key>` (Linear PAT — no "Bearer" prefix).
Endpoint: https://api.linear.app/graphql

We hand-write the queries to avoid pulling in @linear/sdk (not React-
friendly + 100 KB+).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from .base import IssueTrackerProvider, IntegrationError, with_retry


LINEAR_GQL = "https://api.linear.app/graphql"


PRIORITY_TO_LINEAR = {
    # Linear uses 0=No priority, 1=Urgent, 2=High, 3=Medium, 4=Low
    "critical": 1,
    "high": 2,
    "medium": 3,
    "low": 4,
}


class LinearProvider(IssueTrackerProvider):
    name = "linear"

    def __init__(self, token: str, team_id: str):
        self.token = token
        self.team_id = team_id

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": self.token,  # NB: no "Bearer " prefix
            "Content-Type": "application/json",
        }

    async def _gql(self, query: str, variables: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        async def _go():
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    LINEAR_GQL,
                    headers=self._headers(),
                    json={"query": query, "variables": variables or {}},
                )
                if r.status_code >= 500:
                    raise IntegrationError(r.status_code, r.text, retriable=True)
                if r.status_code >= 400:
                    raise IntegrationError(r.status_code, r.text, retriable=False)
                data = r.json()
                if data.get("errors"):
                    msg = (data["errors"][0] or {}).get("message", "GQL error")
                    # Auth errors come back as 200 with errors[].extensions.code
                    code = (data["errors"][0].get("extensions") or {}).get("code")
                    if code in ("UNAUTHENTICATED", "FORBIDDEN"):
                        raise IntegrationError(401, msg, retriable=False)
                    raise IntegrationError(400, msg, retriable=False)
                return data.get("data") or {}
        return await with_retry(_go)

    async def verify_credentials(self) -> Dict[str, Any]:
        d = await self._gql("query { viewer { id name email } }")
        v = d.get("viewer") or {}
        return {
            "ok": True,
            "workspace": "linear.app",
            "display_name": v.get("name"),
            "email": v.get("email"),
            "user_id": v.get("id"),
        }

    async def list_projects_or_teams(self) -> List[Dict[str, Any]]:
        d = await self._gql(
            "query { teams(first: 100) { nodes { id key name } } }",
        )
        nodes = ((d.get("teams") or {}).get("nodes") or [])
        return [{"id": n["id"], "name": f"{n['name']} ({n['key']})"} for n in nodes]

    async def _resolve_state_id(self, name: str) -> Optional[str]:
        d = await self._gql(
            "query($team: String!) { team(id: $team) { states { nodes { id name type } } } }",
            {"team": self.team_id},
        )
        states = (((d.get("team") or {}).get("states") or {}).get("nodes") or [])
        target = (name or "").lower()
        for s in states:
            if (s.get("name") or "").lower() == target:
                return s["id"]
        # Fallback: type=completed
        for s in states:
            if (s.get("type") or "").lower() == "completed":
                return s["id"]
        return None

    async def create_issue(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        body_md = payload.get("body_md") or ""
        priority_value = PRIORITY_TO_LINEAR.get(
            (payload.get("priority_key") or "").lower(), 0,
        )
        labels = payload.get("labels") or []
        # Linear requires labelIds, not names. Resolving by name on every
        # create is overkill for v1 — stash labels into the body instead.
        if labels:
            body_md += "\n\n" + " ".join(f"`{lbl}`" for lbl in labels)
        d = await self._gql(
            (
                "mutation($input: IssueCreateInput!) { "
                "issueCreate(input: $input) { success issue { id identifier url } } }"
            ),
            {
                "input": {
                    "teamId": self.team_id,
                    "title": (payload.get("title") or "Greenlight: case failed")[:240],
                    "description": body_md,
                    "priority": priority_value,
                },
            },
        )
        ok = ((d.get("issueCreate") or {}).get("success"))
        issue = ((d.get("issueCreate") or {}).get("issue") or {})
        if not ok or not issue.get("id"):
            raise IntegrationError(500, "Linear issueCreate returned !success", retriable=False)
        return {
            "id": issue["id"],
            "key": issue.get("identifier") or "",
            "url": issue.get("url") or "",
        }

    async def add_comment(self, issue_id: str, body: str) -> Dict[str, Any]:
        d = await self._gql(
            (
                "mutation($input: CommentCreateInput!) { "
                "commentCreate(input: $input) { success comment { id } } }"
            ),
            {"input": {"issueId": issue_id, "body": body}},
        )
        ok = ((d.get("commentCreate") or {}).get("success"))
        if not ok:
            raise IntegrationError(500, "Linear commentCreate failed", retriable=False)
        return {"ok": True, "id": ((d.get("commentCreate") or {}).get("comment") or {}).get("id")}

    async def transition_issue(self, issue_id: str, target: str) -> Dict[str, Any]:
        state_id = await self._resolve_state_id(target or "Done")
        if not state_id:
            raise IntegrationError(400, f"Linear: no state matching '{target}'", retriable=False)
        d = await self._gql(
            (
                "mutation($id: String!, $input: IssueUpdateInput!) { "
                "issueUpdate(id: $id, input: $input) { success } }"
            ),
            {"id": issue_id, "input": {"stateId": state_id}},
        )
        if not ((d.get("issueUpdate") or {}).get("success")):
            raise IntegrationError(500, "Linear issueUpdate failed", retriable=False)
        return {"ok": True}

    async def get_issue(self, issue_id: str) -> Dict[str, Any]:
        d = await self._gql(
            "query($id: String!) { issue(id: $id) { id identifier title state { name type } url } }",
            {"id": issue_id},
        )
        return d.get("issue") or {}

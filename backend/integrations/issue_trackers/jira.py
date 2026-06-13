"""Phase D — Atlassian Jira Cloud provider (REST API v3).

Auth: HTTP Basic with `email:api_token` (Atlassian's documented pattern).
Body: ADF (Atlassian Document Format) — we ship a minimal builder that
covers paragraph, code_block, link, and bullet_list. Anything richer
isn't worth the implementation cost.

Endpoints used:
    GET  /rest/api/3/myself                      — verify credentials
    GET  /rest/api/3/project/search              — list projects
    POST /rest/api/3/issue                       — create
    POST /rest/api/3/issue/{key}/comment         — add comment
    GET  /rest/api/3/issue/{key}/transitions     — find transition id
    POST /rest/api/3/issue/{key}/transitions     — transition

Rate limit: Jira Cloud allows ~10 req/s/instance — well within our auto-
create / auto-close cadence (a handful per failed run). We do NOT add a
token-bucket in v1.
"""
from __future__ import annotations

import base64
from typing import Any, Dict, List

import httpx

from .base import IssueTrackerProvider, IntegrationError, with_retry


def _adf_paragraph(text: str) -> Dict[str, Any]:
    return {
        "type": "paragraph",
        "content": [{"type": "text", "text": text or ""}],
    }


def _adf_link(text: str, href: str) -> Dict[str, Any]:
    return {
        "type": "paragraph",
        "content": [{
            "type": "text",
            "text": text,
            "marks": [{"type": "link", "attrs": {"href": href}}],
        }],
    }


def _adf_code_block(text: str, language: str = "text") -> Dict[str, Any]:
    return {
        "type": "codeBlock",
        "attrs": {"language": language},
        "content": [{"type": "text", "text": text or ""}],
    }


def _adf_bullet_list(items: List[str]) -> Dict[str, Any]:
    return {
        "type": "bulletList",
        "content": [
            {
                "type": "listItem",
                "content": [_adf_paragraph(t)],
            }
            for t in items
        ],
    }


def build_adf_doc(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"type": "doc", "version": 1, "content": [b for b in blocks if b]}


def build_create_issue_body(
    project_key: str,
    summary: str,
    description_blocks: List[Dict[str, Any]],
    *,
    issue_type: str = "Bug",
    priority_name: str | None = None,
    labels: List[str] | None = None,
) -> Dict[str, Any]:
    fields: Dict[str, Any] = {
        "project": {"key": project_key},
        "summary": summary[:240],
        "description": build_adf_doc(description_blocks),
        "issuetype": {"name": issue_type},
    }
    if priority_name:
        fields["priority"] = {"name": priority_name}
    if labels:
        fields["labels"] = list({lbl for lbl in labels if lbl})
    return {"fields": fields}


class JiraProvider(IssueTrackerProvider):
    name = "jira"

    def __init__(self, base_url: str, email: str, token: str, project_key: str):
        self.base_url = (base_url or "").rstrip("/")
        self.email = email
        self.token = token
        self.project_key = project_key

    def _auth_header(self) -> str:
        b = base64.b64encode(f"{self.email}:{self.token}".encode()).decode()
        return f"Basic {b}"

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": self._auth_header(),
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def _request(self, method: str, path: str, *, json: Any = None,
                        params: Any = None) -> httpx.Response:
        async def _go():
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.request(
                    method,
                    f"{self.base_url}{path}",
                    headers=self._headers(),
                    json=json,
                    params=params,
                )
                if r.status_code >= 500:
                    raise IntegrationError(r.status_code, r.text, retriable=True)
                if r.status_code >= 400:
                    raise IntegrationError(r.status_code, r.text, retriable=False)
                return r
        return await with_retry(_go)

    async def verify_credentials(self) -> Dict[str, Any]:
        r = await self._request("GET", "/rest/api/3/myself")
        me = r.json()
        return {
            "ok": True,
            "workspace": self.base_url.replace("https://", "").replace("/", ""),
            "account_id": me.get("accountId"),
            "display_name": me.get("displayName"),
            "email": me.get("emailAddress"),
        }

    async def list_projects_or_teams(self) -> list[Dict[str, Any]]:
        r = await self._request(
            "GET", "/rest/api/3/project/search",
            params={"maxResults": 100},
        )
        out = []
        for p in r.json().get("values", []):
            out.append({"id": p.get("key"), "name": p.get("name")})
        return out

    async def create_issue(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        # Caller-side `payload` is the high-level dict (title, body_text,
        # priority_name, labels, screenshot_url, trace_url, exec_url,
        # extra_blocks). Translate to ADF here.
        blocks: List[Dict[str, Any]] = []
        if payload.get("body_intro"):
            blocks.append(_adf_paragraph(payload["body_intro"]))
        if payload.get("error"):
            blocks.append(_adf_code_block(payload["error"], language="text"))
        meta_lines: List[str] = []
        for k in ("environment", "execution_id", "case_id", "ts"):
            if payload.get(k):
                meta_lines.append(f"{k}: {payload[k]}")
        if meta_lines:
            blocks.append(_adf_bullet_list(meta_lines))
        if payload.get("steps_preview"):
            blocks.append(_adf_paragraph("Last steps:"))
            blocks.append(_adf_bullet_list(payload["steps_preview"][:3]))
        for label, href in [
            ("Open in Greenlight", payload.get("exec_url")),
            ("Last screenshot", payload.get("screenshot_url")),
            ("Playwright trace.zip", payload.get("trace_url")),
        ]:
            if href:
                blocks.append(_adf_link(label, href))

        body = build_create_issue_body(
            project_key=self.project_key,
            summary=payload.get("title", "Greenlight: case failed"),
            description_blocks=blocks,
            priority_name=payload.get("priority_name"),
            labels=payload.get("labels") or ["greenlight"],
        )
        r = await self._request("POST", "/rest/api/3/issue", json=body)
        d = r.json()
        key = d.get("key", "")
        return {
            "id": d.get("id") or key,
            "key": key,
            "url": f"{self.base_url}/browse/{key}" if key else "",
        }

    async def add_comment(self, issue_id: str, body: str) -> Dict[str, Any]:
        adf = build_adf_doc([_adf_paragraph(body)])
        r = await self._request(
            "POST",
            f"/rest/api/3/issue/{issue_id}/comment",
            json={"body": adf},
        )
        return {"ok": True, "id": (r.json() or {}).get("id")}

    async def transition_issue(self, issue_id: str, target: str) -> Dict[str, Any]:
        # Resolve target to a transition id by name (case-insensitive).
        r = await self._request(
            "GET",
            f"/rest/api/3/issue/{issue_id}/transitions",
        )
        target_lc = (target or "").lower()
        match = next(
            (t for t in r.json().get("transitions", [])
             if (t.get("name") or "").lower() == target_lc
             or (t.get("to", {}).get("name") or "").lower() == target_lc),
            None,
        )
        if not match:
            raise IntegrationError(
                400,
                f"Jira: no transition named '{target}'",
                retriable=False,
            )
        await self._request(
            "POST",
            f"/rest/api/3/issue/{issue_id}/transitions",
            json={"transition": {"id": match["id"]}},
        )
        return {"ok": True}

    async def get_issue(self, issue_id: str) -> Dict[str, Any]:
        r = await self._request("GET", f"/rest/api/3/issue/{issue_id}")
        return r.json()

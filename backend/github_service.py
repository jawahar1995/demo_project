"""GitHub webhook signature validation + PR comment posting."""
import hmac
import hashlib
import logging
import httpx
from typing import Optional

logger = logging.getLogger(__name__)


def verify_signature(secret: str, payload: bytes, signature_header: Optional[str]) -> bool:
    if not signature_header or not secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    expected = f"sha256={digest}"
    return hmac.compare_digest(expected, signature_header)


def render_preview_url(template: str, branch: str) -> str:
    if not template:
        return ""
    safe_branch = branch.replace("/", "-").replace("_", "-").lower()
    return template.replace("{branch}", safe_branch).replace("{BRANCH}", branch)


async def post_pr_comment(token: str, repo: str, pr_number: int, body: str) -> bool:
    """Post a comment to a GitHub PR. repo='owner/name'. Returns True on success."""
    if not token or not repo or not pr_number:
        return False
    url = f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(url, headers=headers, json={"body": body})
            if r.status_code in (200, 201):
                return True
            logger.warning(
                "GitHub PR comment post failed: status=%s body=%s",
                r.status_code,
                r.text[:300],
            )
            return False
    except Exception as e:
        logger.warning("GitHub PR comment post exception: %s", e)
        return False


def build_pr_comment(execution: dict, frontend_url: str, project_id: str) -> str:
    status = execution.get("status", "unknown")
    passed = execution.get("passed", 0)
    failed = execution.get("failed", 0)
    total = execution.get("total_cases", 0)
    exec_id = execution.get("id")
    plan_name = execution.get("plan_name", "Default")
    env_name = execution.get("env_name") or "Default"
    badge = "✅ PASSED" if status == "passed" else ("❌ FAILED" if status == "failed" else f"⚠️ {status.upper()}")
    replay_link = f"{frontend_url.rstrip('/')}/projects/{project_id}/executions/{exec_id}"
    gh = execution.get("github") or {}
    branch = gh.get("branch") or ""
    matched = (gh.get("matched_rule") or {})
    rule_line = ""
    if matched.get("pattern"):
        rule_line = f"_Branch rule: `{matched['pattern']}` → env={env_name}, plan={plan_name}_\n"
    elif branch:
        rule_line = f"_Branch: `{branch}` · env={env_name} · plan={plan_name}_\n"
    body = (
        f"### Greenlight · {badge}\n\n"
        f"| Total | Passed | Failed |\n"
        f"|------:|-------:|-------:|\n"
        f"| {total} | {passed} | {failed} |\n\n"
        f"{rule_line}"
        f"[▶ Open replay viewer]({replay_link})\n\n"
        f"_Automated AI QA run · execution `{exec_id}`_\n"
    )
    return body


def _gh_headers(token: str) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers



async def _gh_get(token: str, path: str, params: Optional[dict] = None):
    """GET a GitHub API path; returns parsed JSON or None on failure."""
    url = f"https://api.github.com{path}"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(url, headers=_gh_headers(token), params=params or {})
            if r.status_code == 200:
                return r.json()
            logger.warning("GitHub GET %s failed: %s %s", path, r.status_code, r.text[:200])
    except Exception as e:
        logger.warning("GitHub GET %s exception: %s", path, e)
    return None


def _shape_files(files: list) -> list:
    """Normalise GitHub `files` entries to {filename, status, patch}."""
    out = []
    for f in files or []:
        out.append({
            "filename": f.get("filename") or "",
            "status": f.get("status") or "modified",
            "additions": f.get("additions") or 0,
            "deletions": f.get("deletions") or 0,
            "patch": (f.get("patch") or "")[:4000],
        })
    return out


async def fetch_commit_changes(token: str, repo: str, sha: str) -> Optional[dict]:
    """Single commit → {sha, message, files[{filename,status,patch}]}."""
    data = await _gh_get(token, f"/repos/{repo}/commits/{sha}")
    if not data:
        return None
    return {
        "sha": data.get("sha") or sha,
        "message": ((data.get("commit") or {}).get("message") or "")[:500],
        "files": _shape_files(data.get("files")),
    }


async def fetch_pr_changes(token: str, repo: str, pr_number: int) -> Optional[dict]:
    """PR → {pr_number, title, branch, files[...]} (first 100 files)."""
    pr = await _gh_get(token, f"/repos/{repo}/pulls/{pr_number}")
    files = await _gh_get(
        token, f"/repos/{repo}/pulls/{pr_number}/files", params={"per_page": 100},
    )
    if pr is None and files is None:
        return None
    return {
        "pr_number": pr_number,
        "title": ((pr or {}).get("title") or "")[:300],
        "message": ((pr or {}).get("body") or "")[:1000],
        "branch": ((pr or {}).get("head") or {}).get("ref") or "",
        "sha": ((pr or {}).get("head") or {}).get("sha") or "",
        "files": _shape_files(files if isinstance(files, list) else []),
    }


async def fetch_compare_changes(token: str, repo: str, base: str, head: str) -> Optional[dict]:
    """base...head range → combined files + commit messages."""
    data = await _gh_get(token, f"/repos/{repo}/compare/{base}...{head}")
    if not data:
        return None
    msgs = [
        ((c.get("commit") or {}).get("message") or "").split("\n")[0][:200]
        for c in (data.get("commits") or [])[:30]
    ]
    return {
        "base": base,
        "head": head,
        "message": "\n".join(msgs),
        "shas": [c.get("sha") for c in (data.get("commits") or [])[:30]],
        "files": _shape_files(data.get("files")),
    }


async def fetch_recent_commits(
    token: str, repo: str, branch: Optional[str] = None, limit: int = 10,
) -> list:
    """Most recent commits on a branch → [{sha, message}] (no patches)."""
    params = {"per_page": max(1, min(int(limit or 10), 30))}
    if branch:
        params["sha"] = branch
    data = await _gh_get(token, f"/repos/{repo}/commits", params=params)
    out = []
    for c in data or []:
        out.append({
            "sha": c.get("sha") or "",
            "message": ((c.get("commit") or {}).get("message") or "").split("\n")[0][:200],
        })
    return out


async def create_check_run(
    token: str, repo: str, head_sha: str, name: str = "Greenlight E2E Tests",
) -> Optional[dict]:
    """Create a GitHub Check Run for a commit and return the check run dict.
    Returns None on failure."""
    if not token or not repo or not head_sha:
        return None
    url = f"https://api.github.com/repos/{repo}/check-runs"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    body = {
        "name": name,
        "head_sha": head_sha,
        "status": "in_progress",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "output": {
            "title": "Greenlight tests running...",
            "summary": "Greenlight E2E test execution is in progress.",
        },
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(url, headers=headers, json=body)
            if r.status_code in (200, 201):
                return r.json()
            logger.warning(
                "GitHub create check run failed: status=%s body=%s",
                r.status_code,
                r.text[:300],
            )
            return None
    except Exception as e:
        logger.warning("GitHub create check run exception: %s", e)
        return None


async def update_check_run(
    token: str,
    repo: str,
    check_run_id: int,
    conclusion: str,
    title: str,
    summary: str,
) -> bool:
    """Update a GitHub Check Run with final results.
    `conclusion` is one of: success, failure, neutral, cancelled, skipped, timed_out, action_required.
    Returns True on success."""
    if not token or not repo or not check_run_id:
        return False
    url = f"https://api.github.com/repos/{repo}/check-runs/{check_run_id}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    body = {
        "status": "completed",
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "conclusion": conclusion,
        "output": {
            "title": title,
            "summary": summary,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.patch(url, headers=headers, json=body)
            if r.status_code == 200:
                return True
            logger.warning(
                "GitHub update check run failed: status=%s body=%s",
                r.status_code,
                r.text[:300],
            )
            return False
    except Exception as e:
        logger.warning("GitHub update check run exception: %s", e)
        return False


async def post_check_and_comment(
    token: str,
    repo: str,
    head_sha: str,
    pr_number: int,
    execution: dict,
    frontend_url: str,
    project_id: str,
) -> bool:
    """Full CI feedback flow: create+complete a check run + post PR comment.
    Chains the operations so PR authors see both the commit-status check
    AND the rich comment with pass/fail details in one notification.
    Returns True if at least the comment succeeded.
    """
    total = execution.get("total_cases", 0)
    passed = execution.get("passed", 0)
    failed = execution.get("failed", 0)
    plan_name = execution.get("plan_name", "")
    exec_id = execution.get("id", "")

    check_name = f"Greenlight / {plan_name}" if plan_name else "Greenlight E2E Tests"
    check = await create_check_run(token, repo, head_sha, name=check_name)

    if total:
        conclusion = "success" if failed == 0 else "failure"
    else:
        conclusion = "neutral"

    title = (
        f"✅ {passed}/{total} passed"
        if failed == 0
        else f"❌ {failed}/{total} failed"
    )
    summary = (
        f"**{plan_name or 'Test run'}** — {title}\n\n"
        f"| Total | Passed | Failed |\n"
        f"|------:|-------:|-------:|\n"
        f"| {total} | {passed} | {failed} |\n\n"
        f"[Open replay viewer]({frontend_url.rstrip('/')}/projects/{project_id}/executions/{exec_id})\n\n"
        f"_execution `{exec_id}`_"
    )

    if check:
        check_id = check.get("id") or check.get("data", {}).get("id")
        if check_id:
            await update_check_run(token, repo, check_id, conclusion, title, summary)

    comment_body = build_pr_comment(execution, frontend_url, project_id)
    return await post_pr_comment(token, repo, pr_number, comment_body)

from datetime import datetime, timezone

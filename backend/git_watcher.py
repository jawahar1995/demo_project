"""GitHub remote commit watcher (v1.9.2).

Polls the **remote GitHub repository** for new commits on the watched branch
and schedules change-driven testing on a per-project basis.

Why GitHub API instead of local git
────────────────────────────────────
The previous implementation read the *local* .git HEAD (source="local_git").
That meant uncommitted or locally-committed-but-not-pushed commits could
appear in the Changes tab.  Users want to see only commits that have been
pushed to GitHub, so we poll the GitHub API directly:

  GET /repos/{owner}/{repo}/commits?sha={branch}&per_page=1

This ensures:
  • Only commits visible on the remote repository are analysed.
  • source is always "github_push" — LOCAL_GIT never appears.
  • Branch filtering uses the project's ``watch_branch`` setting.
  • Diff is fetched from the GitHub API (no local git required).

Projects **without** a ``github_repo`` configured are skipped — they
cannot be polled remotely, so no spurious entries are created.

The watcher polls every 30 s.  Webhook-triggered runs still work as before
(they bypass this loop entirely and are handled in routes/system.py).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("greenlight.git_watcher")


# ---------------------------------------------------------------------------
# Branch-filter helper (unchanged from v1.9.1)
# ---------------------------------------------------------------------------

def _branch_matches(current_branch: str, watch_branch: Optional[str]) -> bool:
    """Return True when the watcher should process commits on *current_branch*.

    Rules:
      * ``watch_branch`` is blank / None  → match everything (watch all branches).
      * Otherwise compare case-insensitively, also accepting a
        ``refs/heads/`` prefix so callers don't have to normalise.
    """
    if not watch_branch or not watch_branch.strip():
        return True
    wb = watch_branch.strip().lower().removeprefix("refs/heads/")
    cb = current_branch.strip().lower().removeprefix("refs/heads/")
    return cb == wb


# ---------------------------------------------------------------------------
# GitHub API helpers (thin wrappers around github_service._gh_get)
# ---------------------------------------------------------------------------

async def _latest_remote_commit(
    token: str, github_repo: str, branch: str
) -> Optional[Dict[str, Any]]:
    """Return the latest commit object on *branch* from the GitHub API.

    Returns None if the API call fails or the branch does not exist.
    """
    from github_service import _gh_get

    data = await _gh_get(
        token,
        f"/repos/{github_repo}/commits",
        params={"sha": branch, "per_page": 1},
    )
    if not data or not isinstance(data, list) or not data:
        return None
    return data[0]


async def _commit_details_from_github(
    token: str, github_repo: str, sha: str
) -> Optional[Dict[str, Any]]:
    """Fetch diff details for *sha* from the GitHub API.

    Returns a dict compatible with the change_analysis pipeline:
      { sha, message, files: [{filename, status, additions, deletions, patch}] }
    """
    from github_service import fetch_commit_changes

    return await fetch_commit_changes(token, github_repo, sha)


# ---------------------------------------------------------------------------
# Main watcher loop
# ---------------------------------------------------------------------------

async def git_commit_watcher_loop(db) -> None:
    """Forever loop: poll GitHub for new remote commits and trigger change-driven testing.

    Only projects with ``commit_testing_enabled=True`` **and** a configured
    ``github_repo`` (owner/repo) are polled.  Projects without a remote
    repository are skipped — no LOCAL_GIT entries are ever created.
    """
    from change_analysis import schedule_change_driven_testing

    logger.info(
        "GitHub remote commit watcher starting. "
        "Only remote commits on the configured branch will trigger analysis."
    )

    # Warm-up: let migrations and startup hooks finish first.
    await asyncio.sleep(10)

    while True:
        try:
            # ── 1. Load all projects with commit testing enabled ─────────────
            cursor = db.projects.find({"commit_testing_enabled": True}, {"_id": 0})
            projects: List[Dict] = await cursor.to_list(200)

            for project in projects:
                project_id: str = project["id"]
                github_repo: str = "".join((project.get("github_repo") or "").split())

                # Skip projects without a remote repository.
                if not github_repo:
                    logger.debug(
                        "Remote watcher: project %s has no github_repo — skipping.",
                        project_id,
                    )
                    continue

                # ── 2. Resolve GitHub token ──────────────────────────────────
                try:
                    from crypto_service import decrypt_secret
                    raw_token: str = project.get("github_token") or ""
                    token: str = decrypt_secret(raw_token) if raw_token else ""
                except Exception:
                    token = ""

                # ── 3. Determine the branch to watch ────────────────────────
                watch_branch: str = (project.get("watch_branch") or "").strip()
                # If no watch_branch configured, use the repo's default branch.
                poll_branch = watch_branch or "HEAD"

                # ── 4. Fetch the latest remote commit ────────────────────────
                try:
                    commit_obj = await _latest_remote_commit(token, github_repo, poll_branch)
                except Exception as exc:
                    logger.debug(
                        "Remote watcher: failed to fetch latest commit for %s/%s: %s",
                        github_repo, poll_branch, exc,
                    )
                    continue

                if not commit_obj:
                    logger.debug(
                        "Remote watcher: no commit data returned for %s/%s — "
                        "check token scope or branch name.",
                        github_repo, poll_branch,
                    )
                    continue

                head_sha: str = (commit_obj.get("sha") or "").strip()
                if not head_sha:
                    continue

                # ── 5. Resolve the actual branch name from the API response ──
                # When we polled "HEAD" GitHub resolves it; extract the ref.
                remote_branch = (
                    watch_branch
                    or (commit_obj.get("commit") or {}).get("ref")
                    or poll_branch
                )

                # ── 6. Skip if already processed ─────────────────────────────
                last_processed: str = project.get("last_processed_commit_sha") or ""
                if last_processed == head_sha:
                    continue

                existing = await db.change_analyses.find_one(
                    {"project_id": project_id, "shas": head_sha}
                )
                if existing:
                    await db.projects.update_one(
                        {"id": project_id},
                        {"$set": {"last_processed_commit_sha": head_sha}},
                    )
                    continue

                logger.info(
                    "Remote watcher: new commit %s on %s/%s for project %s — "
                    "triggering change-driven testing.",
                    head_sha, github_repo, remote_branch, project_id,
                )

                # ── 7. Fetch diff from GitHub API (not local git) ─────────────
                try:
                    commit_info = await _commit_details_from_github(
                        token, github_repo, head_sha
                    )
                except Exception as exc:
                    logger.error(
                        "Remote watcher: failed to get commit details for %s from %s: %s",
                        head_sha, github_repo, exc,
                    )
                    continue

                if not commit_info:
                    logger.warning(
                        "Remote watcher: GitHub returned no diff for commit %s in %s — skipping.",
                        head_sha, github_repo,
                    )
                    continue

                # ── 8. Build change-set payload ───────────────────────────────
                change_set: Dict[str, Any] = {
                    "source": "github_push",          # Never "local_git"
                    "repo": github_repo,
                    "branch": remote_branch,
                    "sha": head_sha,
                    "shas": [head_sha],
                    "message": commit_info.get("message") or "",
                    "files": commit_info.get("files") or [],
                    "watch_branch": watch_branch or "(all)",
                }

                # Mark processed before scheduling to prevent duplicate runs.
                await db.projects.update_one(
                    {"id": project_id},
                    {"$set": {"last_processed_commit_sha": head_sha}},
                )

                # ── 9. Schedule the analysis + execution pipeline ─────────────
                schedule_change_driven_testing(
                    db,
                    project,
                    change_set,
                    update_plan=bool(project.get("commit_testing_update_plan", True)),
                )

        except Exception as exc:
            logger.exception("Error in git_commit_watcher_loop: %s", exc)

        # Poll GitHub every 30 seconds (lower than before because we hit the
        # remote API; GitHub's rate limit is 5 000 requests/hour for auth'd calls).
        await asyncio.sleep(30)

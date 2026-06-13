# Change-driven testing — test what changed, automatically

When a commit or PR lands, Greenlight reads the **diff**, asks the LLM
what it impacts, optionally appends **targeted test cases** for exactly
that change, runs them on the **branch-matched environment**, and
reports back (PR comment + check run, Slack/Teams summaries). Every
analysis is stored so "what did you test for commit X and why" is
always answerable — see the **Changes** tab on the project page.

## Pipeline

```
commit / PR / range / "last N commits"
  → fetch diff (patch excerpts, capped)
  → LLM analysis: {summary, impacted_areas, test_focus, risk, skip_testing}
  → (optional) append targeted cases to the plan   ← human-editable, like any plan
  → run on: branch-rule env → explicit env → active env → project URL
  → existing reporting fans out
```

Docs/CI-only changes are detected (`skip_testing`) and skipped with a
recorded reason. If the AI is unreachable, the existing plan still runs
unmodified — the webhook never silently drops a push.

## Automatic — on every push (single commit)

1. Project settings → **GitHub**: set *Repository*, *GitHub token*
   (enables patch fetch + PR feedback), *Webhook secret*.
2. In the GitHub repo webhook, add the **`push`** event alongside
   `pull_request`, pointing at `/api/github/webhook/{project_id}`.
3. Toggle **"Test every pushed commit"** on. Optionally toggle
   **"Add targeted cases for changes"** (on by default) — off means
   "analyze + run the existing plan only".

Azure DevOps: point a **Code pushed** Service Hook at
`/api/integrations/azure/webhook/{project_id}` (secret via `?secret=`,
`X-Azure-Signature`, or Basic-auth password). Without a PAT the
analysis uses commit messages only.

## Manual — a batch of commits, a PR, a range

Project settings → GitHub → **"Test recent commits now"**, or the API:

```bash
POST /api/projects/{id}/change-testing
{ "recent": 5, "branch": "develop" }      # last N commits
{ "pr_number": 42 }                        # one PR
{ "base": "main", "head": "feature-x" }   # compare range
{ "shas": ["abc123", "def456"] }          # specific commits
# optional: "env_id": "...", "update_plan": false
```

Poll `GET /api/projects/{id}/change-analyses` or watch the **Changes**
tab. From Teams chat: `test pr 42 on <project>` / `test last 3 commits`.

## Environment routing

Add `env_id` or `env_name` to a branch rule to pin a branch pattern to
an environment:

```json
"branch_rules": [
  {"pattern": "release/*", "env_name": "Staging", "plan_id": "plan_…"},
  {"pattern": "main",      "env_id": "env_…"}
]
```

Resolution order: matched branch rule → explicit `env_id` on the
request → project's active environment → project URL (Default).

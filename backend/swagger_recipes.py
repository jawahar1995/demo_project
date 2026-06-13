"""Production-ready curl recipes injected into the public Swagger UI.

Swagger's built-in `curl` export is purely schema-driven — it gets you a
payload that works for a single request, but it loses the real-world
patterns our /cicd docs teach: polling with `jq`, exiting non-zero on
failure, chaining trigger→wait→download. This module ships the richer
snippets and a tiny JS that injects them next to Swagger's "Try it out"
panel.

Keyed by OpenAPI `operationId`. Unknown endpoints fall through to a
generic curl-with-Bearer template rendered at runtime.
"""

# The SAMPLE_* constants keep recipes readable and testable. Each recipe is
# plain shell — the reader copies, replaces the `<placeholders>`, and runs.

TRIGGER_CHAIN = """# 1. Trigger a run
EXEC_ID=$(curl -s -X POST \\
  "${BASE}/api/projects/${PROJECT_ID}/execute" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer ${TOKEN}" \\
  -d '{"trigger":"cicd"}' | jq -r '.id')
echo "started: $EXEC_ID"

# 2. Poll until complete (exit non-zero on failure so CI fails)
while true; do
  STATUS=$(curl -s "${BASE}/api/executions/$EXEC_ID" \\
    -H "Authorization: Bearer ${TOKEN}" | jq -r '.status')
  echo "status: $STATUS"
  case "$STATUS" in passed|failed|stopped) break;; esac
  sleep 5
done
[ "$STATUS" = "passed" ] || exit 1

# 3. Pull the report artifact
curl -s "${BASE}/api/executions/$EXEC_ID/export?fmt=xlsx" \\
  -H "Authorization: Bearer ${TOKEN}" \\
  -o qa-report.xlsx
"""

POLL_ONE = """# Block until the execution is complete, exit non-zero on failure
while true; do
  STATUS=$(curl -s "${BASE}/api/executions/${EXECUTION_ID}" \\
    -H "Authorization: Bearer ${TOKEN}" | jq -r '.status')
  echo "status: $STATUS"
  case "$STATUS" in passed|failed|stopped) break;; esac
  sleep 5
done
[ "$STATUS" = "passed" ] || exit 1
"""

EXPORT_REPORT = """# Download the run report — formats: xlsx, csv, pdf
curl -s "${BASE}/api/executions/${EXECUTION_ID}/export?fmt=xlsx" \\
  -H "Authorization: Bearer ${TOKEN}" \\
  -o qa-report.xlsx
"""

LIST_EXECUTIONS = """# List only CI/CD-triggered executions for a project
curl -s "${BASE}/api/projects/${PROJECT_ID}/executions?trigger=cicd,api" \\
  -H "Authorization: Bearer ${TOKEN}" | jq '.'
"""

LOGIN = """# Login — returns a 7-day JWT you'll attach to every subsequent call
TOKEN=$(curl -s -X POST "${BASE}/api/auth/login" \\
  -H "Content-Type: application/json" \\
  -d '{"email":"you@team.com","password":"••••••••"}' | jq -r '.token')
echo "Bearer ${TOKEN}"
"""

SUGGEST_CAPTURES = """# Scan a plan for capture opportunities (heuristic + AI)
curl -s -X POST \\
  "${BASE}/api/plans/${PLAN_ID}/suggest-captures?use_ai=true" \\
  -H "Authorization: Bearer ${TOKEN}" | jq '.suggestions'
"""

ADMIN_OLDEST_TICKETS = """# Admin: N oldest still-open support tickets (oldest-first)
curl -s "${BASE}/api/admin/oldest-open-tickets?limit=5" \\
  -H "Authorization: Bearer ${TOKEN}" | jq '.'
"""

AUTO_FIX_LINKAGE = """# Rewrite hardcoded emails/passwords to shared-vars + auto-link sign-in
curl -s -X POST "${BASE}/api/plans/${PLAN_ID}/auto-fix-linkage" \\
  -H "Authorization: Bearer ${TOKEN}" | jq '.diff, .lint'
"""


# Map operationId -> recipe. New endpoints without a recipe fall through
# to a generic template rendered at request time by the injected JS.
RECIPES: dict[str, dict] = {
    "start_execution_api_projects__project_id__execute_post": {
        "title": "Full CI pipeline — trigger → poll → download",
        "body": TRIGGER_CHAIN,
        "intro": "The same three-step chain taught on /cicd, ready to drop into any pipeline.",
    },
    "get_execution_api_executions__execution_id__get": {
        "title": "Poll this execution until it finishes",
        "body": POLL_ONE,
        "intro": "Block the pipeline until the run settles, exit non-zero on red.",
    },
    "export_execution_api_executions__execution_id__export_get": {
        "title": "Download the report artifact",
        "body": EXPORT_REPORT,
        "intro": "Pull the XLSX/CSV/PDF — attach it to the build.",
    },
    "list_executions_api_projects__project_id__executions_get": {
        "title": "List CI/CD-triggered runs only",
        "body": LIST_EXECUTIONS,
        "intro": "Same filter as the Executions tab in the UI.",
    },
    "login_api_auth_login_post": {
        "title": "Get a JWT",
        "body": LOGIN,
        "intro": "Attach `Authorization: Bearer $TOKEN` to every subsequent call.",
    },
    "suggest_captures_endpoint_api_plans__plan_id__suggest_captures_post": {
        "title": "Suggest capture steps for cross-case linkage",
        "body": SUGGEST_CAPTURES,
        "intro": "Heuristic + AI analysis returns producer→consumer capture suggestions.",
    },
    "oldest_open_tickets_api_admin_oldest_open_tickets_get": {
        "title": "Oldest open support tickets (admin)",
        "body": ADMIN_OLDEST_TICKETS,
        "intro": "Admin token required — drives the Dashboard widget.",
    },
    "auto_fix_plan_linkage_api_plans__plan_id__auto_fix_linkage_post": {
        "title": "One-click plan linkage auto-fix",
        "body": AUTO_FIX_LINKAGE,
        "intro": "Rewrites legacy plans to use shared_vars + proper produces/consumes edges.",
    },
}


def get_recipes_payload() -> dict:
    """Return the JSON blob embedded into the Swagger HTML response."""
    return RECIPES

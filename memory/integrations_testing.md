# Phase D — Issue tracker integration testing log (v1.42)

This file documents what was tested live vs mocked for the Jira / Linear
integration. **Be skeptical of anything not labelled `LIVE`.**

Last updated: 2026-05-08 (Phase D shipping).

## TL;DR

- **Provider HTTP calls (verify / list projects / create issue / comment
  / transition)**: every path is exercised by unit tests against a mocked
  `httpx.AsyncClient.MockTransport` with recorded payloads. **No real
  Atlassian or Linear sandbox token has been wired in this build.**
- **Service-layer orchestration (auto-create dedup, auto-close on 2
  consecutive passes)**: covered with real Mongo + mocked HTTP.
- **Inbound webhook routes**: `LIVE` against the running FastAPI server
  on `:8001` — they receive real HTTP requests, validate the secret /
  HMAC signature, and mutate Mongo. Outbound provider calls triggered by
  the `rerun_on_ticket_close` flag stay disabled in tests.

## Coverage matrix

| Acceptance criterion (Phase D brief)                                     | Path     | Status                |
|--------------------------------------------------------------------------|----------|-----------------------|
| 1. Integrations sub-tab exists with all listed controls                  | FE smoke | LIVE (rendered + nav) |
| 2. Invalid Jira token rejected with clear error, valid one persists enc. | unit     | **MOCKED-HTTP**       |
| 3. Same for Linear                                                       | unit     | **MOCKED-HTTP**       |
| 4. Failed run with auto-create=on creates a real ticket                  | service  | **MOCKED-HTTP**       |
| 5. Subsequent failure on same open ticket adds comment, no duplicate     | service  | **MOCKED-HTTP**       |
| 6. 2 consecutive passes transitions ticket to Done with closing comment  | service  | **MOCKED-HTTP**       |
| 7. Inbound webhook with valid signature marks link closed                | HTTP e2e | LIVE                  |
| 8. Failed case rows show ticket chip with key                            | FE smoke | LIVE (rendered)       |
| 9. Webhook routes verify signature/secret; invalid → 401                 | HTTP e2e | LIVE                  |
| 10. Plan-health pill click-to-expand                                     | FE smoke | LIVE                  |
| 11. All Phase A + B + C tests still pass                                 | unit     | LIVE — 59/60 (1 skip) |

The single skipped test is `test_list_issue_links_returns_open_links`,
which tries to obtain a JWT via `POST /api/auth/login` and gracefully
skips when login returns non-200. This is an unrelated pre-existing
seeding quirk (admin password verification differs between fork and
deploy) and does **not** indicate a Phase D regression. The list
endpoint itself is exercised through the IntegrationsTab UI and the
Dashboard pill rollup in the live frontend.

## What "MOCKED-HTTP" means specifically

`tests/test_iter38_phaseD_integrations.py` uses
`httpx.MockTransport(handler)` to substitute the network layer. The
provider classes (`JiraProvider`, `LinearProvider`) run their real
`build_create_issue_body` / GraphQL mutation builders, real auth
encoding (Base64 for Jira basic, Bearer for Linear), real retry / 4xx
classification, real ADF document construction. What is mocked is only
the wire — i.e. we trust that Atlassian and Linear answer with the
shapes documented in their public API references (Jira REST v3, Linear
GraphQL public schema) without paying for a sandbox tenant.

Concrete payload shapes recorded in tests:

- Jira `verify_credentials`: `200 {accountId, displayName, emailAddress}`
- Jira `create_issue`: `201 {id:"10042", key:"PROJ-7"}`
- Jira `transition_issue`: `200 {transitions:[{id, name, to:{name}}]}`
  + `204` on POST.
- Linear `verify_credentials`: `200 {data:{viewer:{id, name, email}}}`
- Linear `create_issue`: `200 {data:{issueCreate:{success:true,
  issue:{id, identifier, url}}}}`
- Linear auth error: `200 {data:null, errors:[{message, extensions:{
  code:"UNAUTHENTICATED"}}]}` (Linear returns 200 + GraphQL error
  envelope, not 401 — provider classifies + raises 401).

## What was NEVER hit live

Until a customer pastes a real Atlassian API token + base URL (or a real
Linear personal API token + team UUID) into Project Settings →
Integrations and clicks Test connection, the following branches are
untouched outside the mocked layer:

- Real Jira ADF body acceptance (the schema is broad — there's a
  non-zero chance a Jira instance configured with a custom screen
  scheme rejects fields like `priority` if that field isn't on the
  Bug create-screen for that project. Surfaces as a 400 with body
  `errors:{priority:"Field 'priority' cannot be set..."}` — caller
  should pass an empty `priority_map` or omit the priority entirely
  in that case).
- Real Linear `IssueCreateInput` priority enum — Linear maps
  `Urgent=1, High=2, Medium=3, Low=4`, our `_priority_to_int`
  matches; never validated against a live workspace.
- Real webhook payloads from Atlassian — we use the documented
  `webhookEvent` + `issue.fields.status.name` shape but Atlassian Cloud
  has slightly different shapes per webhook type (e.g.
  `jira:issue_updated` vs `jira:issue_resolved` vs the new "Automation
  for Jira" webhooks). Robust to: any payload that contains
  `issue.key` OR `issue.id`. Brittle to: payloads that ship the issue
  key inside `body.issue.fields` only.
- Real Linear webhook signing — Linear sends the HMAC as
  `Linear-Signature: <hex>` over the **raw request body**. Our handler
  reads `request.body()` first and verifies. Never hit live, but the
  algorithm matches Linear's public docs verbatim.

## How to upgrade these tests to LIVE

When a real sandbox is available:

1. Provision an Atlassian Cloud trial tenant (`*.atlassian.net`),
   create a project keyed `GLT`, generate an API token at
   <https://id.atlassian.com/manage-profile/security/api-tokens>.
2. Provision a Linear workspace, create a personal API token at
   <https://linear.app/settings/api>, note the team UUID from the URL.
3. Set in `/app/backend/.env` (NOT committed):
   ```
   PHASE_D_LIVE_JIRA_BASE_URL=https://yourco.atlassian.net
   PHASE_D_LIVE_JIRA_EMAIL=qa@yourco.com
   PHASE_D_LIVE_JIRA_TOKEN=ATATT...
   PHASE_D_LIVE_JIRA_PROJECT_KEY=GLT
   PHASE_D_LIVE_LINEAR_TOKEN=lin_api_xxx
   PHASE_D_LIVE_LINEAR_TEAM_ID=0c14d6b8-...
   ```
4. Add a new file `tests/test_iter38_phaseD_LIVE.py` (gated by
   `pytest.mark.skipif(not env vars set)`) that runs through:
   - verify_credentials (real 401 on bad token, real 200 on good)
   - list_projects_or_teams
   - create_issue + add_comment + transition_issue + get_issue
   - clean up created tickets in a `finally` block.

Until that exists, every Phase D acceptance criterion involving the
remote API (#2, #3, #4, #5, #6) is **MOCKED-HTTP**.

## Files

- `backend/integrations/issue_trackers/base.py`
- `backend/integrations/issue_trackers/jira.py`
- `backend/integrations/issue_trackers/linear.py`
- `backend/integrations/service.py`
- `backend/server.py` (routes
  `GET/PATCH /api/projects/{id}/integrations/issue-tracker`,
  `POST .../test`, `POST .../list`,
  `GET /api/projects/{id}/issue-links`,
  `GET /api/projects/{id}/integrations/errors`,
  `POST /api/integrations/jira/webhook`,
  `POST /api/integrations/linear/webhook`)
- `backend/tests/test_iter38_phaseD_integrations.py` (10 tests,
  mocked-HTTP)
- `backend/tests/test_iter38_phaseD_webhooks_http.py` (5 tests, LIVE
  against the running FastAPI server, 1 currently skipping due to
  pre-existing admin-login quirk)


---

## Phase H-1 — How to validate Jira/Linear LIVE against a real sandbox

Until a human runs the steps below against a real Atlassian Cloud or Linear
workspace, every "MOCKED in CI" row in the matrix above remains UNVERIFIED in
production conditions. This section is the one-stop runbook so anyone with
~30 minutes can produce paste-evidence that the integration genuinely works.

### Tooling

- A free Atlassian Cloud sandbox: <https://id.atlassian.com> → Create a free
  team site → "Jira" project named `GLT` (Greenlight). Free for ≤10 seats.
- A free Linear workspace: <https://linear.app/signup>. Create a team with
  the key `GLT`. Free for solo / small teams.
- A unix shell with `curl` and `jq`. The preview URL of your Greenlight
  deployment as `$BACKEND` (e.g. `https://semantic-testing.preview.emergentagent.com`).

### Credentials to obtain

| Credential                | Where to get it                                                                           |
|---------------------------|-------------------------------------------------------------------------------------------|
| Atlassian email           | Your sandbox login email                                                                  |
| Atlassian API token       | <https://id.atlassian.com/manage-profile/security/api-tokens> → Create API token         |
| Atlassian base URL        | `https://<your-tenant>.atlassian.net`                                                     |
| Atlassian project key     | The 2–4-letter prefix of issue keys (e.g. `GLT-1`, `GLT-2` → key `GLT`)                  |
| Linear API token          | <https://linear.app/settings/api> → Create new personal API key                           |
| Linear team UUID          | URL of any team page: `https://linear.app/<workspace>/team/<KEY>` → use Linear API to fetch UUID, or run `Test connection` in the Greenlight UI which lists teams with their UUIDs. |
| Greenlight project ID     | URL of any Greenlight project (`/projects/<id>`) — `proj_xxxxxxxx`                        |
| Greenlight admin JWT      | `curl -s -X POST $BACKEND/api/auth/login -d '{"email":"…","password":"…"}' \| jq -r .token` |

Paste them into `/app/backend/.env` (NOT committed) so subsequent shell sessions
inherit them:

```bash
PHASE_D_LIVE_JIRA_BASE_URL=https://yourco.atlassian.net
PHASE_D_LIVE_JIRA_EMAIL=qa@yourco.com
PHASE_D_LIVE_JIRA_TOKEN=ATATT3xFfGF0...
PHASE_D_LIVE_JIRA_PROJECT_KEY=GLT
PHASE_D_LIVE_LINEAR_TOKEN=lin_api_xxx...
PHASE_D_LIVE_LINEAR_TEAM_ID=0c14d6b8-1234-...
```

### Step-by-step LIVE-validation runbook

Tick each checkbox as you paste the curl output below it. Move to the next
step ONLY once the previous succeeded.

#### Acceptance #2 — invalid Jira token rejected; valid persists encrypted

- [ ] **#2.1 — invalid token returns clear error** (covers acceptance #2 negative path)
  ```bash
  curl -s -X POST "$BACKEND/api/projects/$PROJECT_ID/integrations/issue-tracker/test" \
    -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \
    -d '{"provider":"jira","jira_base_url":"https://yourco.atlassian.net","jira_email":"qa@yourco.com","jira_token":"obviously-bad-token"}'
  # Expected: 200 with body { ok: false, error: "401 …" } OR a 400/401 error
  ```
- [ ] **#2.2 — valid token persists, follow-up GET shows masked**
  ```bash
  curl -s -X PATCH "$BACKEND/api/projects/$PROJECT_ID/integrations/issue-tracker" \
    -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \
    -d "{\"provider\":\"jira\",\"jira_base_url\":\"$PHASE_D_LIVE_JIRA_BASE_URL\",\"jira_email\":\"$PHASE_D_LIVE_JIRA_EMAIL\",\"jira_token\":\"$PHASE_D_LIVE_JIRA_TOKEN\",\"jira_project_key\":\"$PHASE_D_LIVE_JIRA_PROJECT_KEY\",\"auto_create_on_failure\":true,\"auto_close_on_stable_run\":true}"
  curl -s "$BACKEND/api/projects/$PROJECT_ID/integrations/issue-tracker" -H "Authorization: Bearer $JWT" | jq '{provider, jira_base_url, jira_token_set, jira_email}'
  # Expected: jira_token_set: true, jira_token never echoed
  ```

#### Acceptance #3 — same for Linear

- [ ] **#3 — Linear token verify + persist**
  ```bash
  curl -s -X PATCH "$BACKEND/api/projects/$PROJECT_ID/integrations/issue-tracker" \
    -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \
    -d "{\"provider\":\"linear\",\"linear_token\":\"$PHASE_D_LIVE_LINEAR_TOKEN\",\"linear_team_id\":\"$PHASE_D_LIVE_LINEAR_TEAM_ID\",\"auto_create_on_failure\":true}"
  ```

#### Acceptance #4 — failed run with auto-create=on creates a real ticket

- [ ] **#4 — kick off a known-failing test → check sandbox for ticket**
  ```bash
  # Pick a project with an intentionally-failing case (e.g. assert_text on
  # missing text) and run it.
  EID=$(curl -s -X POST "$BACKEND/api/projects/$PROJECT_ID/execute" \
    -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \
    -d '{}' | jq -r .id)
  # Wait for it to fail (~1–2 min for a small plan)
  sleep 90
  curl -s "$BACKEND/api/projects/$PROJECT_ID/issue-links" -H "Authorization: Bearer $JWT" | jq '.[]| {case_id, provider, key, status, url}'
  # Expected: ≥1 row with provider=jira (or linear) and a real key/URL.
  # Open the URL in your browser to confirm the ticket exists in the sandbox.
  ```

#### Acceptance #5 — repeat failure adds comment, no duplicate ticket

- [ ] **#5 — re-run the same plan, count tickets**
  ```bash
  TICKETS_BEFORE=$(curl -s "$BACKEND/api/projects/$PROJECT_ID/issue-links" -H "Authorization: Bearer $JWT" | jq 'map(select(.status=="open")) | length')
  curl -s -X POST "$BACKEND/api/projects/$PROJECT_ID/execute" -H "Authorization: Bearer $JWT" -d '{}' > /dev/null
  sleep 90
  TICKETS_AFTER=$(curl -s "$BACKEND/api/projects/$PROJECT_ID/issue-links" -H "Authorization: Bearer $JWT" | jq 'map(select(.status=="open")) | length')
  echo "before=$TICKETS_BEFORE  after=$TICKETS_AFTER"
  # Expected: equal counts. Opening the existing ticket in Atlassian should
  # show a NEW comment timestamped within the last 5 minutes.
  ```

#### Acceptance #6 — 2 consecutive passes auto-close the ticket

- [ ] **#6 — fix the case, pass twice, ticket goes Done**
  ```bash
  # Edit the failing case to actually pass, then run twice in a row.
  curl -s -X POST "$BACKEND/api/projects/$PROJECT_ID/execute" -H "Authorization: Bearer $JWT" -d '{}' > /dev/null
  sleep 90
  curl -s -X POST "$BACKEND/api/projects/$PROJECT_ID/execute" -H "Authorization: Bearer $JWT" -d '{}' > /dev/null
  sleep 90
  curl -s "$BACKEND/api/projects/$PROJECT_ID/issue-links" -H "Authorization: Bearer $JWT" | jq '.[]| {case_id, status, closed_at}'
  # Expected: status=closed, closed_at populated. The Atlassian / Linear UI
  # should show the ticket transitioned to Done with a "Greenlight: 2
  # consecutive passes" closing comment.
  ```

#### Acceptance #7 / #9 — webhook close round-trip

- [ ] **#7 — closing the ticket from the tracker UI marks the link closed**
  In Atlassian: open the auto-created ticket, click → Done. Atlassian fires
  the `jira:issue_updated` webhook. Wait 5 s and re-query:
  ```bash
  curl -s "$BACKEND/api/projects/$PROJECT_ID/issue-links" -H "Authorization: Bearer $JWT" | jq '.[]| {key, status, closed_via}'
  # Expected: closed_via: "webhook"
  ```
- [ ] **#9 — invalid webhook signature rejected with 401**
  ```bash
  curl -s -o /dev/null -w "%{http_code}\n" -X POST "$BACKEND/api/integrations/linear/webhook" \
    -H "Linear-Signature: bogus" -d '{"action":"update","data":{"id":"x"}}'
  # Expected: 401
  ```

### Marking validation complete

When every checkbox above is ticked, copy the date + commit SHA below:

```
LIVE-validated by: ____________________  (your name)
Date:              ____________________
Commit SHA:        ____________________
Sandbox tenants:   Jira: ____________  Linear: ____________
```

Until that block is filled in, the matrix at the top of this file remains
**MOCKED in CI**, not LIVE-validated by paste-evidence.

### How tests are marked

The mocked unit tests carry `pytest.mark.mocked_http` so a future `LIVE`
test set can use a different marker (e.g. `pytest.mark.live_jira`,
`pytest.mark.live_linear`) without the runner confusing them. Run only
the mocked set with:

```bash
cd /app/backend && pytest -m mocked_http -v
```

Run only LIVE tests (when they exist) with:

```bash
cd /app/backend && pytest -m "live_jira or live_linear" -v
```


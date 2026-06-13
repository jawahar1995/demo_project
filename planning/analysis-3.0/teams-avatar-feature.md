# Greenlight Testing Agent — Microsoft Teams Chattable Avatar (Feature Spec)

**Version:** 1.0 (created as part of Analysis 2.0 follow-up, 2026)  
**Status:** Spec / planning artifact. No code written.  
**Sources (grounded in analysis-2.0 folder per user request):**  
- `analysis-2.0/09-agentic-vision.md` (core agent direction, touchpoints, Wave 1 hooks, strict implementation rules)  
- `analysis-2.0/01-product-personality.md` (non-negotiable identity + anti-patterns that the avatar must obey)  
- `analysis-2.0/05-implementation-roadmap.md` + `04-gap-synthesis.md` (Wave 2/3 context, what is deferred)  
- `analysis-2.0/07-decision-checklist.md` + `06-pre-launch-gates.md` (launch/strategy lens)  
- User clarification (the exact d) description)  
- Cross-referenced current implementation state (rc3 CHANGELOG, `backend/notify_service.py`, `github_service.py`, `llm_usage.py`, `agent_summary_service.py`, `rate_limit.py`, frontend `AgentSummaryCard.jsx` + chat alerts wizard, existing CI/CD wizard, scheduler, etc. — all read-only for this spec).

**User's exact requirement (d):**  
"support greenlight testing agent to be deployed in microsoft teams as a chattable person/avatar, in which the user can chat to do testing on recent PRs, get testing status or test plan, test reports for their dev, staging, production commits on a given Project, do discovery, create new projects and other suggestions."

This spec turns that sentence + the 2.0 agentic vision into a **working version** — detailed enough that an implementer (or future self) could build it without inventing core contracts.

---

## 1. Overview & Goals

**North-star vision (09 + user d):**  
Greenlight becomes an **agent that adds value across discovery, execution, failure, and reporting** — not only NL plan authoring. The Teams avatar is the conversational surface for that agent, living where many dev teams already collaborate (Microsoft Teams channels, 1:1, or with Azure DevOps / GitHub notifications).

**Primary user stories (directly from d + 09):**
- As a developer in a Teams channel: "@Greenlight what is the test status for PR #347 on the Acme Billing project (staging)?"
- "@Greenlight run discovery on the new checkout flow for dev and propose a plan."
- "@Greenlight show me the latest report + root cause summary for the last 5 commits to main on Project X."
- "@Greenlight create a new project for the mobile-web repo and generate the smoke suite from /login."
- "@Greenlight for the last PR that touched billing, run the affected tests and post the visual diffs + LLM cost."
- The avatar suggests next actions ("3 new flaky cases appeared since yesterday — want me to quarantine the worst one or propose fixes?").

**Scope boundaries (critical — from 01 + 09):**
- **Propose, never auto-commit** for creation, plan changes, or test execution on real environments unless the user explicitly approves in the same conversation (or via a follow-up reaction).
- All artifacts, prompts, results, and conversation logs stay in the user's Mongo/S3 (sovereign data).
- Uses the existing per-user / per-org OpenRouter key + rate limits.
- Explainable by default: every answer includes root cause, proposed steps (when relevant), links back to the Greenlight timeline/report, and LLM cost for the interaction.
- Works for dev / staging / production contexts on a Project (the Project model already supports environments).
- "Recent PRs / commits" implies integration with GitHub or Azure DevOps (existing github_service + webhook 501 gap in W2-2 is the on-ramp).

**Out of scope for v1 of the avatar (per 09 + 2.0 personality):**
- Full autonomous exploration without a starting URL or Project context.
- Telemetry-from-prod test generation (next-gen in 2.0).
- Intent healing that rewrites flows without human approve.
- Mobile native or omnichannel (parked).
- Selling or exfiltrating any run data.

---

## 2. Alignment to Product Personality (01-product-personality.md — non-negotiable)

The avatar must pass every pillar and anti-personality test:

**Core identity (must prove in every chat response):**
- Real browser truth — when it runs tests, they are real Playwright Chromium executions (re-use existing runner).
- AI authors, humans edit — plans and suggestions are proposed as editable JSON plans or natural-language diffs; user approves before commit.
- Explainable healing — every failure answer includes `root_cause` (already added in rc3) + proposed fix.
- Hybrid API + UI — the agent can propose or reference hybrid steps if the Project already uses them.
- Sovereign data — nothing leaves the user's infra. Conversation history that needs persistence is stored in user-owned collections.
- Team-ready — respects org/project RBAC; a chat identity is bound to a Greenlight user with specific roles.

**Emotional tone:**
- Fast first value in chat (one-message status or "here is a 3-bullet summary + link").
- Transparent (cost, model used, confidence, limitations shown).
- Honest (if it can't reach a private repo or the 501 webhook path isn't implemented yet, say so clearly and suggest the workaround).
- Developer-respectful (request IDs, links to full timeline, never hides the "edit in Greenlight" path).

**Anti-personality (will fight the product if violated):**
- Never per-test or per-seat metering inside the chat (commercial is per-deployment).
- Never DOM simulation.
- Never closed-source-only behavior.
- Never hand-written DSL for the plans it proposes.
- Never sell or exfiltrate artifacts.
- Never email-only magic auth for the binding step.

Every spec decision below calls back to one of these.

---

## 3. Current State (rc3 baseline, June 2026)

**What already exists (good foundations):**
- Post-run agent summary (`agent_summary_service.py`, `AgentSummaryCard.jsx`) — LLM release readout on execution detail (shipped as Wave 1 hook from 09).
- `llm_usage` ledger + per-project / per-execution cards (W2-3 is the missing org-level tab).
- Rate limiting per-user on NL generation (rc3).
- Outbound notifications to Slack/Discord/Teams (legacy connectors + workflows) via `notify_service.py` (supports TEAMS_LEGACY_HOST_SUFFIXES and TEAMS_WORKFLOW_HOST_SUFFIXES).
- "Chat alerts setup wizard" (unified for Slack/Teams/Discord) — rc3.
- GitHub service with signature verify + PR comment posting (`github_service.py`).
- Inbound webhook routes exist but return 501 (Jira/Linear/GitHub) — exactly W2-2.
- Scheduler + CI/CD wizard (GitHub Actions, GitLab, CircleCI, Azure) in docs/frontend.
- Discovery (`journey_crawler.py`), NL plan composer, ACTION_REGISTRY, plan orchestrator, execution engine, self-heal, visual + a11y (rc3), PDF/digest reports, failure clusters.
- Orgs, RBAC, projects, environments (dev/staging/prod concepts already modelable).
- `AgentSummaryCard` + root_cause field (explainability).

**What is missing for the full chattable avatar:**
- No Teams bot / incoming message surface (only one-way webhooks today).
- No conversation state or multi-turn memory scoped to a chat thread + Greenlight Project.
- No "chat identity" → Greenlight user + project scoping binding flow.
- No intent router that turns "test the last PR on billing" into discovery + plan + conditional run + report.
- No safe action wrappers that still enforce "propose then approve".
- No audit log of agent-initiated actions.
- W2-2 inbound handlers are the natural on-ramp for "PR opened" events that the avatar can react to proactively ("Hey team, PR #347 just landed on dev — want me to run the affected smoke suite?").

---

## 4. Detailed Requirements

### 4.1 Core Chat Intents (must support the user's exact list)

1. **Status / Report on recent PRs or commits for a Project + environment**
   - "status for PR 347 on Acme Billing (staging)"
   - "report for last 5 commits to main on Project X (prod)"
   - Returns: pass/fail summary, links to timelines, root causes or agent summaries, visual diffs if any, LLM cost for the run(s), flakiness notes.

2. **Get test plan** (existing or proposed for a flow on a recent change)
   - "show me the current test plan for checkout on dev"
   - "propose an updated plan for the new billing page in PR 347"

3. **Discovery**
   - "discover the flows in https://staging.acme.com/checkout (or on Project Y)"
   - "do discovery for the login + signup surface on the mobile-web project"

4. **Create new projects + suggestions**
   - "create a new project for the mobile-web repo using the saas template"
   - "suggest 3 high-value test areas for the new profile settings page"

5. **Run / re-run with context**
   - "run the smoke suite for the last commit on dev for Project Billing"
   - "re-run just the failing cases from the last PR 347 report, with visual assertions"

6. **Other suggestions (proactive / reactive)**
   - The avatar can volunteer: "3 cases in the billing flow have been flaky this week — here is a cluster narrative + one proposed fix that would cover all three."

### 4.2 Non-functional & Guardrails (from 09 + 01)

- Every response that proposes a plan, a run, or a project creation must:
  - Show a short human-readable summary + "Root cause / rationale" when relevant.
  - Include estimated LLM cost for the suggestion itself.
  - Provide a deep link back to the full Greenlight UI (or a one-click "Approve & run in Greenlight" that opens the canvas with the proposal pre-loaded).
  - Default to **dry-run / preview**; commit only on explicit user approval in chat (👍 reaction, "yes do it", or follow-up message).
- Rate limits: reuse/extend the existing per-user sliding window + org-level visibility (W2-3).
- RBAC: the bound Greenlight identity's role on the target project controls what the avatar can propose or trigger.
- Audit: every agent action (discovery call, plan proposal, run trigger) is logged with chat thread id, user, timestamp, cost, outcome. Visible in Greenlight audit widget.
- Explainability: never say "I ran X" without also surfacing the execution id / timeline link.
- Resilience: if a long-running discovery or execution is in flight, the avatar gives a request id and offers "check status later" or "notify me in this thread when done".

### 4.3 Environments & "Recent PRs/Commits"
- Projects already have environments. The avatar must be able to target `dev`, `staging`, `production` (or named environments).
- "Recent PRs/commits" requires at least read access to the git provider (GitHub already has service; Azure DevOps will need equivalent). For MVP the user can say "PR #347 on the Billing project" and the system looks up the linked repo + uses the PR number as context (the actual diff can be fetched later for predictive slices).

---

## 5. Architecture (high level, implementation-friendly)

**Components (new or extended):**
- **Teams Bot Adapter / Receiver** (new): Azure Bot Service or direct "Workflows" + incoming webhook + verification (similar to existing github_service verify_signature). Handles both legacy and modern Teams connectors for inbound.
- **Chat Session Service** (new): Stores lightweight conversation state (thread id from Teams, bound Greenlight user_id + active_project_id, last few turns, pending approvals). Can live in a new `agent_conversations` collection (user-owned).
- **Intent Router** (new or thin layer over existing): Maps natural language + context (current project, last PR mentioned, thread history) to one of: status_query, report_request, discovery, plan_proposal, run_trigger, project_create, suggestion. Re-uses `NlPlanComposer` / ACTION_REGISTRY for plan-related intents.
- **Action Executor (safe wrappers)** (new): 
  - `propose_discovery(project, url, goal)` → returns preview + cost estimate.
  - `propose_plan(project, flow_description)` → returns plan JSON + root_cause style rationale.
  - `trigger_run(project, plan_or_case_ids, env, dry_run=true)` → enqueues via existing scheduler/worker; returns execution id.
  - `get_status(execution_id or pr_context)` → re-uses existing execution + llm_usage + agent summary endpoints.
  - `create_project_from_template(name, repo, template_id)` → calls existing project_templates + create_project (with extra "created_by=agent" tag).
- **Response Renderer**: Turns results into Teams message cards (hero cards, fact sets, buttons for "Approve", "Open in Greenlight", "Show diff"). Supports both text + adaptive cards.
- **Audit & Cost Attribution**: Every call writes to `llm_usage` (already done) + a new `agent_actions` audit collection (project_id, chat_thread, intent, cost, approval_state, execution_id).
- **Auth Binding Flow (one-time per chat or per user):** User says "link me" → avatar gives a short-lived code or deep link to Greenlight "Connect Teams chat" page (new small route) that captures the Teams user id / tenant / thread and binds it to the logged-in Greenlight user + chosen default project. Subsequent messages from that thread are treated as that identity. Revocable in Greenlight settings.

**Re-use (maximize):**
- Existing `journey_crawler`, `nl_case_generator`, `plan_orchestrator`, `ACTION_REGISTRY`, runner, self-heal, visual_assertions, accessibility_audit, `agent_summary_service`, `llm_usage`, rate_limit, RBAC, org/project scoping, github_service (for PR context), notify_service (for proactive pings back into the same thread).
- Existing SSE/timeline for live updates (avatar can say "watch here: <link>" and optionally poll or receive a completion webhook later).

**Storage:** All new collections are Mongo, namespaced under the org/project, TTL or user-controlled retention where appropriate.

---

## 6. Example Multi-Turn Flows (illustrative)

**Flow 1 — Status on recent PR (fast path)**
User: "@Greenlight status for PR 347 on Billing (staging)?"
Avatar: "PR 347 (commit abc123) on Billing/staging — 14/14 passed. 2 self-heals, 1 visual diff accepted by @alice yesterday. LLM cost for run: $0.04. Full timeline: https://.../exec/xyz . Root risks: none flagged by agent summary. Want the report PDF or the cluster view for the last 5 staging runs?"

**Flow 2 — Discovery → Proposal → Approve → Run (propose-not-auto)**
User: "discover the new profile settings page on the web project"
Avatar: [calls discovery] "Found 4 main flows. Here's a proposed 6-case smoke suite focused on profile (edit + save + avatar upload). Estimated LLM cost to generate full plan: $0.02. [shows 3-bullet summary + link to preview in Greenlight]. Approve?"
User: "yes, but only the first 3 cases and target dev"
Avatar: "Created draft plan (id ...). Triggering dry-run on dev now. Execution id 789. I'll post the live link and summary when it finishes."

**Flow 3 — Proactive suggestion (after inbound event or scheduled)**
(Triggered by W2-2 inbound "PR merged to main" or a cron that looks at recent executions)
Avatar (posts in channel): "Heads up Billing team: the last 3 merges to main introduced 2 new flaky cases in the payment flow (cluster narrative: address validation timing). Agent summary suggests one data-driven fix. [link to cluster + proposed plan]. Want me to open a draft PR comment or quarantine them for now?"

---

## 7. Data Model (new or extended collections — user-owned)

- `agent_conversations` (or reuse/extend user_prefs / a new thread-scoped doc): { id, teams_thread_id, teams_tenant, bound_user_id, bound_org_id, default_project_id, last_intent, pending_approval: {type, payload, expires}, created_at, ... }
- `agent_actions` (audit): { id, project_id, conversation_id, actor_user_id, intent, input_summary, output_summary, llm_cost_usd, approval_state ("proposed" | "approved" | "rejected" | "auto_dryrun"), linked_execution_id, linked_plan_id, created_at, ... }
- Extend existing `llm_usage` with `agent_context` (chat_thread, intent) for attribution.
- Optional: lightweight `agent_suggestions` for proactive items the avatar has volunteered but not yet acted on.

All docs carry the standard org/project scoping + RBAC checks on every read/write.

---

## 8. Security, Rate Limits, Privacy

- Binding step requires an authenticated Greenlight session (same as invite/accept flows).
- Every action goes through the same `_exec_access` / `resolve_project_for_user` + role checks as the REST API.
- Rate limits: per bound user (existing) + per chat thread (new bucket, configurable, defaults to same 10/min window).
- Cost visibility: every response that used LLM shows tokens + USD (re-uses W2-3 data).
- Redaction: prompts and outputs go through existing redactor for secrets/PII.
- No persistent storage of raw chat messages from Teams unless the user explicitly enables "store conversation history for this thread" (sovereign choice).
- Webhook / bot secrets: stored encrypted (existing `encrypt_secret` + AUTH_ENCRYPTION_KEY rules from Wave 0).
- SSRF / URL policy still applies when the avatar triggers discovery against a user-supplied URL.

---

## 9. Phased Implementation Plan (suggested order after a + selected c pieces)

**Phase D1 — MVP chat surface + binding + status/report (2–4 weeks)**
- Teams inbound receiver + basic message handler (new route or Azure function that calls internal API).
- Chat session + binding flow (one-time "link" experience).
- Intent: status / report / "last run for PR X".
- Reuse existing execution + llm_usage + agent_summary endpoints.
- Response cards with deep links.
- Audit writes for every interaction.
- Rate limit + cost attribution.

**Phase D2 — Discovery + plan proposal (with approve gate)**
- Wire discovery + NlPlanComposer paths behind propose-only wrappers.
- Multi-turn memory for "refine the plan".
- "Approve & commit to project" button/reaction that calls the real create/update plan endpoint.
- Links back to the canvas for human editing.

**Phase D3 — Trigger runs + richer PR context (depends on W2-2 inbound)**
- Safe run trigger (dry-run first, then real with explicit approval).
- Use W2-2 inbound events (or existing scheduler + github comments) to give the avatar "PR context".
- Proactive posting into the bound thread when a run finishes.

**Phase D4 — Create project + advanced suggestions**
- Project creation from template + repo link.
- Cluster narrative + cross-run suggestions (builds on 09 + failure clusters).
- "Other suggestions" engine (lightweight rules + LLM).

**Phase D5 — Polish, metrics, self-host packaging**
- Per-chat usage visibility (ties to W2-3).
- Config surface in Greenlight (enable avatar per org/project, default project, allowed intents, rate overrides).
- Helm / docker-compose notes for self-host bot registration.
- Public benchmark of "time from PR to Teams summary" vs manual.

Each phase must ship with:
- Personality checklist pass (01).
- Unit + integration tests (existing lane split).
- Quarantine delta non-negative.
- Docs update (including this spec + examples in the Teams setup wizard).

---

## 10. Success Metrics (from 09 + journeys + user d)

- Time from "chat command" to useful answer for status/report: < 15 s (p95).
- % of proposals that receive explicit human approval before commit: > 95% (guardrail).
- Reduction in context-switching (devs stay in Teams/PR for status + basic actions): qualitative + "I only opened Greenlight for X" survey.
- LLM cost attribution accuracy: 100% of avatar interactions visible in the per-org usage tab (W2-3).
- Adoption: X% of projects that have a bound Teams thread after 30 days.
- No violations of propose-not-auto or sovereign data rules in audits.

---

## 11. Risks & Mitigations

- **Scope explosion on d):** Mitigate by strict phases + "propose not auto" as a hard product requirement (visible in every response). The spec itself is the control.
- **Auth / RBAC leaks across orgs in chat:** Binding flow + every action re-validates project membership. Thread un-binding is one click in Greenlight.
- **Cost blow-up from chatty users or loops:** Hard per-user + per-thread rate limits + visible cost in every reply + W2-3 tab. Admin can disable avatar per org.
- **Teams API / connector churn (legacy vs workflows):** Support both in the receiver (notify_service already does); document the preferred modern path.
- **"Black box" perception:** Every answer must surface the "view/edit full details in Greenlight" link + the exact plan JSON or execution id. Root cause + proposed steps always human-readable.
- **Dependency on W2-2 / inbound webhooks for best PR experience:** MVP can work with manual "PR 347" mentions + later auto-enrichment when W2-2 lands. The spec calls this out.
- **Personality drift:** Any PR that touches the avatar must have a reviewer checklist item: "Does this preserve propose-not-auto, sovereign storage, and explainability?"

---

## 12. Open Questions (for you / future design)

- How does a user "invite" the avatar to a specific channel vs 1:1? (Bot membership vs @mention only.)
- Should the avatar have its own "Greenlight Agent" identity in the org members list (with a special role), or is it always acting as the bound human user?
- Multi-project in one chat thread? (e.g. "switch to the mobile project for the next command")
- Proactive notifications: does the avatar post unprompted into channels, or only reply in threads where it was @mentioned?
- Azure DevOps vs GitHub depth for "recent PRs/commits" — which provider first?
- Voice / adaptive cards richness vs plain text for accessibility in Teams.

---

## 13. References & Traceability

- 09-agentic-vision.md (touchpoints table, three Wave 1 hooks, implementation note)
- 01-product-personality.md (pillars + anti + elevator line + messaging wedges)
- 05 + 04 (Wave context, what is Tier B vs parked, W2-2 as inbound foundation)
- rc3 CHANGELOG (what already shipped that we build on)
- Existing code paths (notify_service Teams support, agent_summary_service, rate_limit, github_service, llm_usage, CI wizard docs)

---

**This spec is intentionally self-contained and "working-version" detailed.** It can be used directly as the design input for an implementation track (or a future "execute-plan" on d).

When you are ready to move on d (after a + the okay c pieces), we can turn sections 5–9 into concrete tasks, acceptance tests (drawing from the journey blueprints), and PR-sized chunks while staying inside the personality guardrails.

(End of teams-avatar-feature.md)
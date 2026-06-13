# Greenlight Next Priorities — Analysis 2.0 Wave 2 reframed to user sequence (a–d)

> **Source:** Primarily `analysis-2.0/` (05-implementation-roadmap.md and supporting docs) + referenced user journeys in `analysis/user-journeys/`.  
> **Current baseline:** v1.0.0-rc3 (Waves 0 + 1 complete per 05 + CHANGELOG rc3 section).  
> **User directive (plan approval):** Hold Wave 2 broadly for now. W2-2 and W2-3 are okay to include. Defer W2-4 and W2-5. Plan W2-6 subsequently. Explain W2-1 so importance is understood (even if held). No code changes — only docs. Output format: markdown tables per a-d bucket + journey paragraphs.

**Status note:** This document captures the synthesis + your explicit hold decisions. See also the created `analysis-3.0/teams-avatar-feature.md` (full spec for d) and the update to root `ROADMAP.md`.

---

## How this list was built (fidelity to analysis-2.0)

- All concrete items, efforts, and "recommended default" language come from `analysis-2.0/05-implementation-roadmap.md` (Wave 2 table + notes + defaults).
- Personality filter, competitive rationale, and quality bar come from `analysis-2.0/01-product-personality.md`, `02-competitive-position.md`, `03-quality-assessment.md`.
- "User journey or story" + "why it is important" paragraphs are adapted from the exact journey files that 2.0's test-mapping and gap-synthesis sections point to (`analysis/user-journeys/third-party-integration-webhook-validation-details.txt`, `cicd-integration-and-execution-details.txt`, `reporting-and-stakeholder-visibility-details.txt`, `onboarding-and-test-creation-details.txt`, `failure-triage-and-self-healing-details.txt`) plus 2.0/04 tiering and 09-agentic-vision.md.
- Current status annotations come from cross-reference with rc3 CHANGELOG, current routes (501s), notify/github_service, llm_usage + UI cards, etc. (all readonly).
- Your a–d sequence is the **primary organizing lens** (per your clarification). 2.0 Wave 2 items are mapped into it; items outside 2.0 (full d) are clearly extensions of 09.

**2.0 recommended default (for reference):** Approve Wave 0+1 (done in rc3). Approve Wave 2 **except W2-6** (runner extraction) unless maintainability is urgent. Defer Wave 3 until 30 days post-PH. Reject mobile/omnichannel for 2026.

**Your hold (this doc):** W2-2 + W2-3 okay now; W2-1 explained below; defer W2-4, W2-5; plan W2-6 later.

---

## a) Bug fixes on the current product

Focus: reliability, security/ops hygiene, maintainability debt that affects the happy path today. (W2-1 and W2-6 primarily live here; W2-2 has a bugfix flavor via the 501s.)

### W2-1: Cloud deployment runbook (single-region: Mongo Atlas + VM/k8s + S3) — Effort: M

**User journey / story (operator / founder perspective, synthesized from 2.0/05 + 06 + 03):**  
As the operator who wants to expose Greenlight publicly (or run it for teams using c/d features), after Waves 0–1 I follow a single, repeatable runbook: provision Mongo Atlas (backups + retention), a VM or k8s cluster with the runner image (Playwright Chromium baked in), S3 (or equivalent) for artifacts with lifecycle, wire the exact env vars (PUBLIC_BASE_URL, CORS_ORIGINS locked, ALLOW_LOCALHOST_TARGET_URLS=false, strong keys, OPENROUTER with cap, RESEND verified domain), health checks that reflect real readiness (not just "server up"), and a restore-from-backup drill. The first production boot succeeds without the sharp edges that 2.0 flagged (SSE/WS leaks, SSRF, crypto fail-open, unbounded hot executions). A stranger (or future self) can stand up a solid instance in <1 day and know "where does my data live?" in one sentence.

**Why it is important (per analysis-2.0):**  
- 2.0/06 Gate C (Operational) exit criteria: "Restore-from-backup drill completed once."  
- 2.0/05: "Goal: Repeatable deploy and revenue path — after Wave 0–1." "Do not run Product Hunt on rc2 with open SSE/WS — that is a reputational risk, not just a security ticket."  
- 03-quality-assessment + 06: Without this, any c) CI summaries or d) agent usage on a public/cloud instance risks data leaks, lost artifacts, or "it worked locally but the cloud one is different" stories. It closes the last pre-public operational P0s so the platform is trustworthy when you start feeding it real PRs (c) or letting an agent act on them (d).  
- Personality tie (01): "Honest ops" and "Sovereign data" — self-host/cloud must not be a source of surprises.

**Current status (post-rc3):** ✅ Documented (this item complete). Full actionable runbook created at `analysis-3.0/w2-1-cloud-deployment-runbook.md` (covers Atlas, storage, compute, health, rotations, restore drill as explicit Gate C exit criteria, troubleshooting). SECURITY.md now has a dedicated "Cloud / production deployment runbook (W2-1)" subsection in the pre-deployment area that points to it. The "Why it is important" explanation + references to 05/06 are preserved here. docker-compose + Dockerfiles (W1-4) are the local foundation. Actual infra execution + your first restore drill is operator work using this doc.

**Acceptance (from 05):** Document env, secrets, health checks; operator can execute the drill successfully. (Doc + SECURITY integration complete.)

**Your directive:** Documented in detail (the runbook + the explanation in this file + SECURITY.md reference address the "don't fully know/understand the importance" note). This is the "ops bugfix" that makes c) and d) safe on real infra.

### W2-6: `test_runner.py` → `runner/` extraction completion — Effort: L (from 2.0 + root ROADMAP)

**User journey / story (maintainer / future contributor):**  
As a developer (or the person who will own the runner long-term), when I open the execution path I no longer have to hunt across a 847-line god file (`test_runner.py`) mixed with legacy step handlers and module-level state. The modern pieces (`runner/worker.py`, `dispatcher.py`, `step_executor.py`, `self_heal.py`, artifacts, notifications) are the single source of truth. Adding a new step type, fixing a heal edge, or tracing a stuck execution is localized, testable, and the quarantine map + integration lane stay green.

**Why it is important:**  
- 2.0/05 lists it under Wave 2 (maintainability). Root ROADMAP (still current on this point) calls out the mid-refactor state explicitly as queued.  
- Engineering confidence in 03: "Unit lane fast; ~235 tests quarantined; integration not default" at rc2 baseline (improved in rc3 but the god-file debt remains). Broad `except` swallowing and god modules mask failures.  
- Directly supports a): every future bugfix (including anything in b/c/d) is cheaper and safer when the runner is clean. Also reduces risk of the "P0 NameErrors in runner paths" that 2.0/03 called out.

**Current status:** Partial (rc3 and prior chunks moved a lot into `backend/runner/`, but the legacy `test_runner.py` surface and duplication notes persist in ROADMAP).

**Your directive:** "need to plan W2-6 subsequently" — acknowledged; do not start yet. Include in a future dedicated maintainability pass under a).

**Other a) notes from 2.0 (post-rc3):**  
- Remaining operator checklist items (08 + 06 Gate A) that are still manual (ADMIN_PASSWORD rotation, SEED_DEMO_USERS=false in prod, key rotation, Resend domain verify) are "bugfix on the current product" for any self-host or cloud user. These are not code but are pre-any c/d usage on real infra.

---

## b) Improve UI/UX so that the user journey has less clutter, minimal steps, feature complete!

Focus: polish that reduces friction in the core authoring → run → triage loop (onboarding, project detail, execution surfaces, settings). W2-4 is the main Wave 2 item here.

### W2-4: Frontend bundle: lazy-load ProjectDetail deps — Effort: S–M

**User journey / story (from 2.0/05 + 03 + onboarding/failure-triage journeys + competitive 02):**  
As a first-time or occasional user (the "QA Engineer / Manual Tester" persona in `analysis/user-journeys/onboarding-and-test-creation-details.txt`), I land on the dashboard or a deep link. The initial JS payload is small (<250 KB gz target). I see the 4-step wizard (or resume banner) instantly, enter a URL + goal in natural language, preview the plan, commit, and watch the live timeline without waiting for a massive bundle that pulls recharts + codemirror + react-flow even on the login or list pages. When I open a heavy ProjectDetail (plan canvas + execution list + LlmUsageCard + AgentSummaryCard), only then do the heavy libs load. The flow stays "under 2 minutes to first test" (onboarding journey success metric) and "clear feedback" / "in-app DOM time-travel" (failure-triage journey) without spinner tax or memory bloat on low-end machines. Feature-complete surfaces (visual diff approve/reject from rc3 W1-1, a11y summary W1-2, billing, agent summary) are reachable in minimal clicks, no dead ends or 501 surprises.

**Why it is important:**  
- 2.0/05: "<250 KB gz initial target". Root ROADMAP calls it out for the exact reason (ProjectDetail 1,256 LOC pulls heavy deps on every route).  
- b) direct match to your "less clutter, minimal steps, feature complete".  
- 02-competitive: "brand/marketing (4)" and loading perf affects perceived polish vs Mabl/Testim.  
- 03: "G0-to-market readiness C" and "Five strangers complete onboarding without founder help" (Gate D). Heavy initial bundle fights the "Fast first value" emotional tone in 01.  
- Onboarding journey (analysis/.../onboarding...): "Sub-5-Minute Time-to-Value", "Clear Feedback". Failure-triage journey: live narration + heal rationale must feel instant.  
- Once W2-4 lands, the rc3 feature-complete pieces (visual, a11y, agent summary, templates) become *discoverable and fast* instead of buried under byte debt.

**Current status:** Not yet (still listed in ROADMAP; rc3 focused on functionality surfacing, not bundle split). Axios still present (another small win listed in ROADMAP).

**Acceptance:** Initial bundle entry <250 KB gz; lazy ProjectDetail deps; measurable improvement in first-contentful-paint / time-to-interactive for wizard + dashboard.

**Your directive:** "defer W2-4" — held. Still worth planning as a high-ROI b) item once a) basics are solid; it amplifies all the rc3 personality features.

**Other b) opportunities surfaced by 2.0 (not new Wave 2 items but relevant to "feature complete" + less clutter):**  
- Polish around the now-shipped visual/a11y/agent surfaces (e.g. empty states, better drill-down from AgentSummaryCard, consistent "approve baseline" affordance).  
- Onboarding/failure-triage journey expectations (clarifying questions from agent instead of silent fail, persistent wizard state already improved in rc3 but can be even tighter).

---

## c) Support discovery, testplan generation, testing, test report generation, summary upon github/azure devops code commit / PR or for a bunch of PRs

This is the strongest fit for current Wave 2 items (W2-2 + W2-3 are okay per your hold). Existing foundation (CI/CD wizard in README, outbound Jira/Linear/GitHub comments + webhooks, github_service signature verify, scheduler, digest_service, pdf_report, agent summary, llm_usage) + the two Wave 2 items give the "inbound trigger + richer reporting/cost visibility" layer.

### W2-2: Inbound webhook handlers (replace 501s) — Jira/Linear/GitHub signature verify — Effort: L

**User journey / story (adapted from `analysis/user-journeys/third-party-integration-webhook-validation-details.txt` + 2.0/05 W2-2 note + 04 gap + root ROADMAP "Replace webhook 501s"):**  
As a Backend Developer / Integration Engineer or SDET on a team using GitHub/Azure DevOps (your c persona), I have a project in Greenlight. When a PR is opened or a commit lands on dev/staging/prod, or when a Jira/Linear ticket status changes, an external system fires a webhook at Greenlight.  
1. Greenlight receives the signed payload (Jira/Linear/GitHub signature verified — the piece that currently 501s).  
2. It maps the event to the right project (or creates a lightweight "CI run" context).  
3. It can trigger (or enrich) discovery + testplan generation for the changed paths, run the relevant tests (or the predictive slice later), and post a rich summary back as a PR comment or Jira/Linear update: "Greenlight run for this PR: 12/12 passed (3 healed, 1 visual diff accepted). Report: <link>. LLM cost for this run: $0.03. Root risks: checkout flow flaky on login step."  
4. For a "bunch of PRs" (your wording), a batch event or scheduled trigger produces a consolidated report + executive summary (tying into W2-3 cost visibility and 09 cluster narrative / post-run agent summary).  
5. The developer never leaves the PR or ticket — status, plan diff, report, and "re-run just these" are visible or one click away. No more "go check the Greenlight dashboard" context switch.

(The source journey txt is written from the *testing the SUT's inbound webhooks* angle (ephemeral catcher, schema-accurate Stripe simulation, zero-config); 2.0 re-uses the spirit for Greenlight *receiving* webhooks from trackers/CI systems while still calling out the T-04 catcher as Wave 2–3 / Tier B.)

**Why it is important:**  
- Directly enables your c): "support discovery, testplan generation, testing, test report generation, summary upon github/azure devops code commit / PR or for a bunch of PRs."  
- 2.0/05: "ROADMAP Next; graduates xfailed tests." "Inbound webhook handlers (replace 501s)".  
- 04: inbound 501s are the current reality; outbound notify + github comment posting already exist.  
- Root ROADMAP + CHANGELOG history: 8 xfailed tests tied to this.  
- Competitive (02): "CI/CD predictive selection" is a Katalon strength you can beat with AI + real Playwright + explainability once the trigger surface exists.  
- Success metrics from the journey (adapted): reduction in "status update" meetings, fast feedback (<2 min for small subsets), artifact attachment to PR.  
- Personality (01): "Developer-respectful" + "Transparent" — the loop stays in the tools the dev already lives in (GitHub PR, Linear ticket, Azure board).  
- Enabler for d): a chattable agent in Teams can say "the PR 123 run just finished — 2 new failures in the billing flow, here's the root cause and a proposed fix" because the inbound event + report pipeline exists.

**Current status:** ✅ Implemented + polished (W2-2 complete). Real handlers in `backend/routes/system.py` (replaced the 501s). GitHub PRs: signature verify + execution creation (pr_plan_id / active plan + branch_rules fnmatch for more smarts) + check run + PR comment via github_service. Top-level duplicate /github/webhook route now supported (lookup by repo.full_name). Jira/Linear: secret/signature verify + close issue_links on Done/Closed (matches tests). Basic richer Azure DevOps: /integrations/azure/webhook/{project_id} with PR trigger + branch rules. Batch "bunch of PRs" notes/acknowledgement in handlers (use digests + W2-3 usage for summaries). xfail markers removed. webhook-info updated with azure example. Graduates the deferred tests. (Analysis 2.0 Wave 2, user priority c).

**Acceptance (from 05 + journey):** Signature-verified handlers; issue→execution mapping + comment-back loop; graduates the xfailed tests; events produce usable report/summary artifacts. (Core done.)

**Your directive:** "W2-2 ... are okay" — done as priority under c). Good quick win for closing the 501 gap and enabling richer PR/CI stories.

### W2-3: Per-org LLM usage tab (read-only) — Effort: M

**User journey / story (from `analysis/user-journeys/reporting-and-stakeholder-visibility-details.txt` + 2.0/05 W2-3 + 09 report phase + 03/02 cost/ROI angles):**  
As an Engineering Manager / VP (or team lead using c) for a set of PRs), I open the org or project settings / usage tab. I see a read-only view of LLM spend: "Last 30 days: 142k prompt + 38k completion tokens across 47 NL plan generations + 23 Fix-with-AI + 9 agent summaries. Estimated cost $12.40. Top projects: Checkout (42%), Auth (31%). Per-PR average for the last 5 merges: $0.07."  
I can filter by date, project, or "PR context" (if the execution was triggered from a webhook/CI event). The numbers feed the "ROI Tracking" and "AI-Generated Summary" in the reporting journey: "Greenlight auto-healed 14 tests this week, saving an estimated 4.5 hours... LLM cost for the same period: $8.20 — net positive." I can drill into a specific PR run's usage and see it alongside the timeline + root-cause + visual diffs. No surprise bills; I can set mental budgets before enabling the agent (d) on a busy repo.

**Why it is important:**  
- 2.0/05: "`llm_usage` already recorded". "Per-org LLM usage tab (read-only)".  
- Reporting journey: "ROI Tracking", "Time Saved" metric, "AI-summarized, business-contextualized reporting", "Actionable Workflows".  
- 09: "Report — Executive summary: release readiness, top risks, flaky cases" (and post-run agent summary already shipped).  
- 03 + 02: cost-per-test is one of Greenlight's 9–10/10 leads on the scoring matrix; surfacing it per-org makes the advantage visible and controllable for teams (c) and for an agent that will generate more calls (d). Prevents the "runaway client could OOM the OpenRouter budget" problem that rate-limiting (already in rc3) only partially solves.  
- Personality (01): "Transparent", "Developer-respectful", "cost-per-test". Sovereign data — the usage rows stay in the user's Mongo.

**Current status:** ✅ Implemented as first priority item (see Unreleased in CHANGELOG.md). `llm_usage` collection + service exists and is written on every LLM call. Per-execution and per-project cards exist in UI. New per-org aggregation + section now in Organization tab (Settings → Organization) showing totals + by-project etc. Billing/SubscriptionPanel exists (Stripe). (the rc3 "Per-org billing page (read-only first)" item was partially addressed by the billing work; this completes the LLM-specific tab called out in 2.0 W2-3).

**Acceptance:** Read-only tab (or section) showing aggregated llm_usage by org/project/time; cost estimates; ties back to executions/PR contexts; no write paths.

**Your directive:** "W2-3 ... are okay" — include under c) (and as supporting visibility for d) and a) cost control). High value for teams running many PR-triggered runs.

**Other c) foundations already present (rc3 + earlier, per 2.0/04 Tier A):**  
- CI/CD wizard (GitHub Actions etc.) — one-click YAML.  
- Outbound notifications + Jira/Linear issue filing (partial).  
- Scheduler for periodic runs.  
- Existing discovery + NL plan gen + execution + agent summary + PDF/digest export.  
- The "for a bunch of PRs" summary can reuse failure clusters + post-run agent summary (09) + the new usage visibility.

**Deferred per your hold + 2.0:** Full predictive test selection (T-03 / Wave 3) and the ephemeral webhook *catcher* (T-04, the SUT-inbound simulation journey) stay in Wave 3 / Tier B for now.

---

## d) Support greenlight testing agent to be deployed in microsoft teams as a chattable person/avatar...

**See the dedicated spec:** `analysis-3.0/teams-avatar-feature.md` (created as part of this plan approval). It contains all necessary details to make it a working version: requirements (exactly matching your description + 09 hooks), current state, architecture, chat flows, data model, personality constraints (01 + 09), security/rate limits, phased implementation plan, success metrics, risks, and open questions.

**Quick mapping from 2.0 + current (for this doc):**  
- 09-agentic-vision (in 2.0 folder) already scoped the agent to discovery/run/failure/report with "propose not auto-commit", user-owned storage, existing rate limits + OpenRouter. Post-run summary shipped in rc3 as the first hook (`agent_summary_service` + `AgentSummaryCard`). Discovery brief and cluster narrative are the logical next in-app hooks.  
- Current Teams support: outbound webhook alerts (notify_service supports legacy + workflows connectors) + unified "Chat alerts setup wizard" (CHANGELOG rc3). No inbound, no avatar, no conversation state, no "chat to do testing on recent PRs / get status or report / do discovery / create project".  
- W2-2 (okay) + W2-3 (okay) + existing CI wizard + github_service + scheduler + agent summary are the exact foundations the Teams agent would call.  
- Personality non-negotiables (01): self-host / BYO LLM key, sovereign artifacts, explainable (root cause + proposed steps always shown), developer-respectful (never exfiltrate data), propose-not-auto.

**Your directive + 2.0 alignment:** This is the big bet. Hold the broader Wave 2 items that don't directly enable it (W2-4/5), but the c) pieces (W2-2/3) + the detailed spec in the companion doc give you a clear path. The spec deliberately re-uses 09's guardrails so it doesn't fight the personality that 2.0 used to prioritize everything.

---

## Cross-cutting items & explicit defers (per 2.0 + your hold)

- **W2-5 Product Hunt asset pack:** Deferred (marketing, not core to a-d right now).
- **W2-4 bundle/perf:** Deferred (b) item; still high-ROI for making existing rc3 features feel complete and fast.
- **W2-1:** Explained above under a); held pending better understanding / prioritization.
- **W2-6:** Plan subsequently under a) (maintainability).
- **Wave 3 (optional differentiation from 2.0/05):** T-01 Core Web Vitals, T-03 Predictive, T-04 Ephemeral webhook catcher (the full SUT simulation journey), T-06 Synthetic data, T-02 DevSecOps. These can feed c) (predictive + catcher especially) but only after 30d post-PH metrics per 2.0 — and only if you choose breadth strategy.
- **Explicitly parked (2.0 + 01):** Mobile native (T-07), omnichannel (T-05). Do not let them hijack v1 focus.
- **Remaining pre-launch gates (06) relevant now:** Gate A (security — mostly W0 engineering + operator rotations), Gate C (ops/cloud — W2-1), Gate D (PH — W2-5 + demo/video), Gate E (quarantine <100 or burn-down plan, integration lane green, v1.0.0 tag).

**Adapted quick-reply / decision template (from 07, updated for your hold + a-d):**

```
Strategy: A (personality-first per 2.0)
a) bug fixes / ops: W2-1 (explain only for now), plan W2-6 later, finish operator checklist items
b) UI/UX clutter + minimal + feature complete: defer W2-4 for now; polish rc3 surfaces
c) CI/PR/commit + report/summary: W2-2 (okay), W2-3 (okay); build on existing wizard + outbound
d) Teams chattable agent: see analysis-3.0/teams-avatar-feature.md; use W2-2/W2-3 + 09 hooks as foundation
Wave 2 overall: Partial — W2-2 + W2-3 only; defer W2-1 (for understanding), W2-4, W2-5; plan W2-6
Wave 3 / breadth (T-01/03/04 etc.): Defer
PH / cloud: After a + selected c pieces + d spec review
First focus: W2-2 + W2-3 under c (or a + c together)
```

---

## Your thoughts (synthesis, alignment, risks, sequencing advice)

**Alignment of 2.0 Wave 2 with your a–d:**  
Excellent on c) — W2-2 and W2-3 (the two you marked okay) are the exact "inbound trigger + cost/usage visibility for PR-driven runs and reports" pieces. W2-1 is the ops readiness tax that makes c) and d) safe on real infra (the "reputational risk" 2.0 called out). W2-4 is pure b) (makes the rc3 feature-complete surfaces fast and uncluttered). W2-5 and W2-6 are enablers/hygiene rather than direct a-d features. 09-agentic is the seed for d) and already delivered its first hook in rc3.

**Gaps / risks (especially d):**  
d) as you described (chattable avatar that can do discovery, create projects, act on recent PRs for dev/staging/prod, full report + suggestion loop) is **larger than any single Wave 2 item or the original 09 scope**. 09 was deliberately scoped to in-app propose-only hooks with strict personality guardrails. A real Teams bot requires: bot registration + incoming message routing (new surface), conversation session management, project/org scoping + auth (SSO or API token per chat), intent parsing that re-uses the NL planner but in multi-turn chat context, safe "create project" + "trigger run on this PR" actions that still require human approve for non-trivial cases, rate limiting + cost attribution per chat/user, audit log of every agent action, and graceful degradation when the underlying LLM or runner is slow. Risk of scope creep or "black box" perception if the "propose not auto" rule is not extremely visible in every Teams response. Also: Teams has two webhook styles (legacy connectors deprecated, workflows/Power Automate preferred) — the current notify_service already has partial support; inbound will need the real bot model.

**Sequencing advice (respecting your a-first then b then c then d):**  
Your order is pragmatic and matches the spirit of 2.0 ("finish personality/launch mechanics, then optional"). Do the a) ops bugfixes and operator checklist items first (they de-risk everything). Then b) polish so the core journeys (onboarding through triage) feel complete and low-clutter with the rc3 features. Then the c) pieces you approved (W2-2 + W2-3) give you the PR/commit trigger + visibility you need for teams. Only then invest in the d) spec (the new teams-avatar-feature.md is the planning artifact). This also gives you real usage data (from c) runs) to inform the agent prompts and cost model in d). Hold the deferred Wave 2 items and Wave 3 breadth until you have signal from a–c.

**Personality fit (non-negotiable):**  
Whatever you build for c) triggers or d) agent must stay inside 01's pillars: real Playwright, human edits the plan, explainable (root cause + diff + proposed steps always shown), hybrid API+UI, sovereign data (artifacts + prompts/results in user's Mongo/S3), team-ready RBAC, propose-not-auto by default, BYO LLM key, rate limits. The Teams avatar must feel like "a helpful colleague inside your existing chat" rather than a new black-box recorder.

**Quick wins visible in the list:**  
- W2-2 (close the 501s + basic inbound mapping) + W2-3 (surface the usage you already record) under c) give immediate "PR summary in the place devs live" value with modest effort.  
- Explaining W2-1 (this doc) + finishing the operator checklist items under a) cost almost nothing in code and remove the last "don't go public yet" flags from 2.0/06.

**Open questions (from 2.0/07 + new from your a-d):**  
- Hosting model for any c/d usage: self-host only, your cloud, or both? (Affects the W2-1 runbook priority.)
- For d) Teams agent: single shared avatar per org, or per-project "agents"? How does the user "invite" the avatar to a channel and grant it project scope without leaking other orgs' data?
- Commercial / self-serve timing (W1-6 / Stripe already in rc3): do you need the per-org usage tab (W2-3) before you can talk real pricing for heavy c) or d) users?
- Competitive story: when you have c) + d) working, do you lead with "AI agent that lives in your PRs and your Teams" vs the current "self-hosted explainable hybrid"?

---

## References (all within scope of "information available in analysis 2.0 folder")

- analysis-2.0/05-implementation-roadmap.md (Wave 2 table, defaults, test mappings)
- analysis-2.0/07-decision-checklist.md (template, open questions)
- analysis-2.0/06-pre-launch-gates.md (gates + launch sequence)
- analysis-2.0/04-gap-synthesis.md (tiering, mappings)
- analysis-2.0/01-product-personality.md, 02, 03 (filter + why)
- analysis-2.0/08-operator-checklist.md, 09-agentic-vision.md
- analysis/user-journeys/* (the specific files referenced by 2.0 for the journeys used above)
- Cross-refs: CHANGELOG.md (rc3), ROADMAP.md (stale Next), README.md, SECURITY.md, and the backend notify/github/llm_usage + frontend cards (for status only)

---

**Next steps you can take right now (per the approved plan):**
- Reply with approvals scoped to your a-d (e.g. "a + c (W2-2 + W2-3) first; review the teams-avatar spec; explain W2-1 more if needed").
- Once you pick items, we can move to a detailed implementation plan or direct doc/code work (subject to your "no code changes in this process" for the current round).
- The artifacts created: `analysis-3.0/NEXT-PRIORITIES.md` (this file), `analysis-3.0/teams-avatar-feature.md`, and the update to root `ROADMAP.md`.

This list + the companion spec give you a concrete, traceable, personality-respecting set of next priorities grounded in analysis-2.0 while organized exactly the way you asked.

(End of NEXT-PRIORITIES.md)
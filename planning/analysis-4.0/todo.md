# Greenlight Pre-Release Todo List (Analysis 4.0)

**Context:**  
This todo synthesizes the work completed in analysis-3.0 (W2-2 inbound webhooks with polishes for Azure/batch/branch-rules/top-level GH route; W2-3 per-org LLM usage; W2-1 cloud runbook documentation + a) ops checklist enhancements in SECURITY.md; updates to CHANGELOG, ROADMAP, NEXT-PRIORITIES.md, tests (xfail removals), and code).  

It is based on:
- analysis-2.0/ (05-implementation-roadmap.md Wave 2/3/4, 06-pre-launch-gates.md, 07-decision-checklist.md, 01-04 personality/gaps/quality, 08-operator-checklist.md, 09-agentic-vision.md)
- analysis-3.0/ (NEXT-PRIORITIES.md reframed to user's a-d sequence + holds: W2-2/W2-3 okay, W2-1 doc, defer W2-4/5, plan W2-6; teams-avatar-feature.md full spec; w2-1-cloud-deployment-runbook.md)
- User's explicit priorities: a) bug fixes/ops first, then b) UI/UX minimal/clutter-free/feature-complete, c) CI/PR/commit discovery+plan+test+report+summary (GitHub/Azure), d) Teams chattable agent/avatar for PRs, status, reports, discovery, create projects, suggestions.
- Current baseline: v1.0.0-rc3 (Waves 0+1 complete)
- Pre-release focus: before public URL / PH / cloud / v1.0 tag. Personality filter (self-host + explainable + hybrid + sovereign) must be preserved. No mobile/omnichannel creep.

**How to use:** Items are ordered roughly by dependency + user's a-d. Update status as you go. Cross-reference files for details. Priorities are my opinion (1=lowest, 5=highest urgency before release, based on 2.0 gates, user's sequence, risk to c/d features, and quality bar from 03).

---

## Item 1: Runner extraction and maintainability (W2-6)
**Item Name:** Complete `test_runner.py` → `runner/` extraction

**Description details:**  
The legacy `test_runner.py` (847 LOC mid-refactor) still contains god-file logic mixed with step handlers and mutable state. Half the modern runner lives in `backend/runner/{worker,dispatcher,step_executor,self_heal,...}`. This item finishes the split so adding steps, debugging heals, or tracing stuck executions is localized and testable.

This directly supports a) (bug fixes on current product) because every future change (including b/c/d) becomes cheaper/safer. It reduces risk of masked failures (broad excepts) and NameErrors in runner paths (flagged in 2.0/03 quality assessment at rc2 baseline, improved but debt remains).

**File references:**  
- analysis-2.0/05-implementation-roadmap.md (W2-6 table + notes)
- analysis-3.0/NEXT-PRIORITIES.md (a) section, W2-6 details + user directive "plan subsequently"
- ROOT ROADMAP.md (Next row: "Finish test_runner.py → runner/ extraction")
- backend/test_runner.py (legacy)
- backend/runner/ (modern pieces)
- backend/tests/ (quarantine map references runner paths)
- CHANGELOG.md (historical refactor notes)

**Priority value (1-5):** 4 (high before release — maintainability debt blocks safe iteration on c) PR triggers and d) agent actions; 2.0 lists as L effort under Wave 2 recommended except W2-6 unless urgent, but post-rc3 it is now urgent for quality bar).

**Why this item:**  
Directly from user's a) "bug fixes on the current product". Without clean runner, adding richer webhook batch summaries, Azure parity, or agent-triggered runs (d) risks introducing hard-to-debug issues. Supports Gate E (engineering quality bar: integration lane green, quarantine <100 or documented burn-down, no P0 NameErrors in runner). 2.0/03 calls out "Broad `except` swallowing in runner (masks failures)" as P2 hygiene.

**Other remarks:**  
Start by extracting remaining legacy step handlers. Add targeted unit tests. Update quarantine map. Low risk if done incrementally (many chunks already landed in rc3). Can be paired with small runner-related bug fixes.

---

## Item 2: Frontend bundle optimization and UX polish (W2-4 + b))
**Item Name:** Lazy-load heavy ProjectDetail deps + general UI/UX clutter reduction + feature-complete minimal journeys

**Description details:**  
`ProjectDetail.jsx` (1,256 LOC) pulls recharts + codemirror + react-flow on initial load, making even login/dashboard pay the byte cost (target <250 KB gz initial). This is W2-4 from 2.0. Combine with broader b) "improve UI/UX so that the user journey has less clutter, minimal steps, feature complete" — polish onboarding (sub-5-min value, clear feedback), failure-triage (live narration + heal rationale), visual/a11y surfaces (now in rc3 but discoverability/empty states), settings tabs, etc.

Make existing rc3 personality features (visual diff approve/reject, a11y summary, agent summary, templates, billing) feel complete and fast with minimal clicks. Reduce context switching.

**File references:**  
- analysis-2.0/05-implementation-roadmap.md (W2-4 table)
- analysis-3.0/NEXT-PRIORITIES.md (b) section + journey refs (onboarding-and-test-creation-details.txt, failure-triage-and-self-healing-details.txt)
- ROOT ROADMAP.md (Next: "Frontend bundle audit + code-splitting on heavy pages", "Replace axios with fetch")
- frontend/src/pages/ProjectDetail.jsx (heavy)
- frontend/src/components/LlmUsageCard.jsx, AgentSummaryCard.jsx, etc. (rc3 features to polish)
- frontend/src/pages/Settings.jsx, OrgSettingsTab.jsx (now has OrgLlmUsage from W2-3)
- craco.config.js, package.json (bundle analysis)
- analysis-2.0/02-competitive-position.md (brand/marketing lag 4/10; loading perf affects polish vs Mabl)

**Priority value (1-5):** 5 (highest before release — directly user's b) after a), amplifies all rc3 features for c/d users, matches Gate D "five strangers complete onboarding without founder help", 2.0/03 "Go-to-market readiness C", personality "Fast first value" + "Transparent").

**Why this item:**  
User's explicit sequence puts b) right after a). Heavy bundle fights minimal steps/clutter-free journeys. Makes W2-2 (PR summaries in GitHub/Teams) and W2-3 (org usage) feel professional. 2.0/05: "Close the biggest *perceived* quality gaps vs Mabl without breadth creep." Competitive opening is self-host + explainability, but bad perf/UX undercuts it.

**Other remarks:**  
Use code-splitting + replace axios (already in ROADMAP). Measure with lighthouse or bundle analyzer. Can start with ProjectDetail lazy load (S-M effort). Ties to W2-4 deferral in user's hold — now time to un-defer after c) foundations (W2-2/3) are solid.

---

## Item 3: Full c) Azure + batch summaries + deeper CI integration
**Item Name:** Richer Azure DevOps webhook parity, batch "bunch of PRs" summaries, integration with existing CI wizard + reports

**Description details:**  
W2-2 now has basic Azure handler (polish done). Enhance to full parity with GitHub (check runs/comments equivalent via Azure APIs, branch rules, pr_plan_id). Support "bunch of PRs" (e.g. check_suite or custom batch payload) that triggers discovery/plan on changed paths + consolidated report + LLM cost summary (tie to W2-3 org usage + 09 cluster narrative + digest_service).

Deepen existing CI wizard (GitHub Actions etc. in docs/frontend) to auto-include webhook secrets, branch rules, and post-webhook summary links. Ensure "upon github/azure devops code commit / PR or for a bunch of PRs" fully works end-to-end: trigger → plan gen → run (real Playwright) → report/summary in PR/board + Teams (d).

**File references:**  
- analysis-3.0/NEXT-PRIORITIES.md (c) section + updated W2-2 polish notes
- analysis-2.0/05 (W2-2, test mapping to cicd-integration-and-execution-details.txt + third-party...)
- analysis-2.0/04 (Tier A cicd journey minus predictive)
- backend/routes/projects/webhooks.py (webhook-info, now has azure example)
- backend/routes/system.py (new Azure handler + batch notes)
- frontend/src/ (CI wizard pages/docs)
- backend/integrations/ (issue_trackers for parity)
- tests/test_iter2_features.py etc. (GitHub PR tests to extend for Azure/batch)

**Priority value (1-5):** 5 (critical for user's c) before release; W2-2 foundations done but "richer" needed for real value; enables d) agent to react to PRs meaningfully).

**Why this item:**  
User's c) explicitly calls out "github/azure devops" and "for a bunch of PRs". 2.0/05 W2-2 "ROADMAP Next; graduates xfailed tests". Without this, the inbound trigger is partial. Ties to personality "Developer-respectful" (stay in their tools) and competitive vs Katalon (CI time).

**Other remarks:**  
Start with Azure full parity (mirror GitHub feedback). Then batch using existing scheduler + new W2-3 data. Update CI wizard YAML templates. Low-medium effort on top of current W2-2. Defer full predictive (Wave 3) unless metrics show pain.

---

## Item 4: Teams agent MVP slice (d) from spec
**Item Name:** Initial chattable Microsoft Teams agent/avatar (binding + status/report + basic PR context)

**Description details:**  
From user's d): "support greenlight testing agent to be deployed in microsoft teams as a chattable person/avatar, in which the user can chat to do testing on recent PRs, get testing status or test plan, test reports for their dev, staging, production commits on a given Project, do discovery, create new projects and other suggestions."

analysis-3.0/teams-avatar-feature.md has full working-version spec (requirements, architecture, data model, phases, personality guardrails from 01+09, risks). Start with MVP: Teams bot registration/inbound receiver (build on existing notify_service outbound + W2-2 webhooks), chat identity binding to Greenlight user+project (one-time link flow), basic intents: "status for PR 347 on Billing (staging)", "show report for last commit on dev", using existing execution + W2-3 usage + 09 agent_summary.

Enforce "propose not auto", store in user Mongo, rate limits, explainability (root cause + links), RBAC.

**File references:**  
- analysis-3.0/teams-avatar-feature.md (the complete spec — phases D1 MVP: binding + status/report)
- analysis-2.0/09-agentic-vision.md (touchpoints, Wave 1 hooks already partially shipped in rc3)
- analysis-2.0/01-product-personality.md (non-negotiables: propose-not-auto, sovereign, explainable)
- backend/notify_service.py (outbound Teams support)
- backend/routes/system.py (W2-2 webhooks as foundation for PR context)
- frontend/src/components/AgentSummaryCard.jsx + agent_summary_service.py (rc3 hook to reuse)
- backend/llm_usage.py + new W2-3 org usage (for cost in chat)

**Priority value (1-5):** 3 (important for differentiation but after a/b/c foundations; spec is ready so low-risk start; 2.0/09 "post-Wave 0"; user's sequence puts d) last).

**Why this item:**  
User's explicit d). 09 in 2.0 is the "agentic vision" post-Wave 0. Current is outbound-only + in-app cards; full avatar is the "chattable person" that makes c) PR data actionable in Teams. Personality alignment required (see spec).

**Other remarks:**  
Follow spec phases: D1 first (binding + status/report on linked project). Use W2-2 for inbound PR events to make proactive. Do not over-scope to full discovery/create yet. Add to analysis-3.0 or new analysis-4.0 subdir for tracking. High "wow" for PH if demo-able.

---

## Item 5: Pre-release engineering quality + gates (Gate E + tests)
**Item Name:** Integration pytest lane fully green on CI, quarantine burn-down, no P0 runner issues, v1.0.0 tag prep

**Description details:**  
From 2.0/06 Gate E: integration lane required on release tag, quarantined <100 or documented burn-down, no P0 NameErrors in runner, CHANGELOG + v1.0.0 tag when gates pass. 2.0/03: unit fast but integration not default; ~235 quarantined at rc2 (improved in rc3 but residue). Full regression confidence requires the split lanes (docs/testing.md).

Run full suite, fix fallout from recent W2-2/3 changes, graduate more tests, ensure webhook handlers + new org usage + runbook paths are covered.

**File references:**  
- analysis-2.0/06-pre-launch-gates.md (Gate E table + launch sequence)
- analysis-2.0/03-quality-assessment.md (test & CI quality, journey coverage, recommended bar before PH)
- backend/pytest.ini (unit vs integration markers)
- docs/testing.md
- backend/tests/ (quarantine_map.json, test_iter* for webhooks/llm)
- backend/conftest.py, pytest.ini
- CHANGELOG.md (rc3 notes on lane split + quarantine guardrails)
- analysis-3.0/NEXT-PRIORITIES.md (cross-refs to gates)

**Priority value (1-5):** 5 (absolute blocker for release per 2.0; "Passing default CI ≠ full regression confidence"; required before any cloud/PH).

**Why this item:**  
Direct from 2.0 gates and user's implicit need for solid c/d (PR triggers must be reliable). 03: "Quality implication: Passing default CI ≠ full regression confidence." Supports "E3: No P0 NameErrors in runner paths".

**Other remarks:**  
Use `make test-integration`. Update quarantine map with reasons. Add coverage for new Azure/batch paths. Do this *after* code polishes but *before* any public deploy. Can run in parallel with Item 1.

---

## Item 6: Execute W2-1 runbook + remaining Gate C / pre-launch ops (a) + Gate A/C)
**Item Name:** Perform cloud deployment + restore drill using the new runbook; complete operator checklist items; lock down remaining Gate A/C

**Description details:**  
Now that `analysis-3.0/w2-1-cloud-deployment-runbook.md` + SECURITY.md references exist, actually provision Atlas/VM/S3 (or k8s), set prod envs (rotated secrets, SEED_DEMO_USERS=false, CORS locked, ALLOW_LOCALHOST=false), deploy, run the restore-from-backup drill (explicit Gate C exit), verify SSE/WS/auth, health, worker monitoring.

Complete manual operator items from analysis-2.0/08 + SECURITY pre-deploy (ADMIN_PASSWORD, key rotations, Resend domain verify, etc.). Ensure no execution artifacts leak without auth.

**File references:**  
- analysis-3.0/w2-1-cloud-deployment-runbook.md (full steps + drill)
- SECURITY.md (pre-deployment checklist + new cloud subsection + production email)
- analysis-2.0/06-pre-launch-gates.md (Gate A security, Gate C operational, launch sequence: Wave 0/1 → Gate A partial → private beta → Gate C → PH)
- analysis-2.0/08-operator-checklist.md
- analysis-2.0/05 (W2-1 + dep graph W0/W2-1 → CLOUD)
- backend/server.py (health, startup, auth middleware)
- .env.example, docker-compose.yml, Dockerfiles

**Priority value (1-5):** 5 (pre-any public/cloud/PH per 2.0; "Do not run Product Hunt on rc2 with open SSE/WS — reputational risk"; user's a) ops first).

**Why this item:**  
W2-1 was "document" but real value is execution for trustworthy c/d deploys. Gate C exit criteria not met until drill done. Remaining checklist items are "bug fixes on current product" for self-host/cloud users.

**Other remarks:**  
Do on staging first. Document your exact commands/bucket names in the runbook file (personalize it). Ties to hosting model question in 2.0/07 checklist. After this + Item 5, you can green-light cloud/PH.

---

## Item 7: b) deeper UX journeys + feature-complete surfaces (onboarding, triage, visual/a11y polish)
**Item Name:** Polish onboarding wizard + failure triage + rc3 visual/a11y/agent surfaces for minimal steps + no clutter

**Description details:**  
Build on rc3 (visual, a11y, agent summary shipped) + W2-3 (org usage in OrgSettingsTab). Make journeys from analysis/user-journeys/ (onboarding-and-test-creation, failure-triage-and-self-healing, cross-env visual) feel complete: sub-5-min first test, clear agent feedback instead of silent fail, easy baseline approve/reject, a11y violation drill-down, resume banner, etc.

Reduce clutter in Settings (now has billing + org usage), ProjectDetail, execution timeline (filter chips, sticky toolbar already good but polish empty states, loading).

**File references:**  
- analysis-2.0/ (user-journeys/ onboarding, failure-triage, cross-environment-visual; 03 quality bar "feature complete")
- analysis-3.0/NEXT-PRIORITIES.md (b) + W2-4 defer note
- frontend/src/ (OnboardingWizard.jsx, ExecutionTimeline*, AgentSummaryCard, visual components from rc3, OrgSettingsTab now with OrgLlmUsage)
- backend/ (accessibility_audit.py, visual_assertions.py — already there)

**Priority value (1-5):** 4 (user's b) sequence after a), makes c/d usable; 2.0/05 "biggest *perceived* quality gaps"; Gate D UX.

**Why this item:**  
Direct user request b). Without it, even perfect webhooks (W2-2) feel clunky. 01 personality "Fast first value" + "Transparent".

**Other remarks:**  
Can interleave with Item 2 (bundle is part of UX perf). Measure with user testing ("five strangers" gate). Low risk, high perceived value.

---

## Item 8: Optional Wave 3 differentiation if breadth strategy chosen (post 30d PH metrics)
**Item Name:** Evaluate and selectively implement Wave 3 items (T-01 Core Web Vitals, T-03 Predictive, T-04 Ephemeral webhook catcher, etc.) only after metrics

**Description details:**  
Per 2.0/05 recommended default + 07 checklist: Defer Wave 3 until 30 days post-PH. These are from old analysis/ T-01..T-06 (perf budgets, predictive selection, webhook catcher for SUT inbound, synthetic data). Only if you choose "B — Breadth-first" strategy.

Include user journey details from analysis/user-journeys/ (performance-budget-*, third-party-integration-webhook-*, etc.) + testcases.

**File references:**  
- analysis-2.0/05 (Wave 3 table + "Only if you confirm 'breadth' strategy", dep graph)
- analysis-2.0/04 (Tier B post-launch differentiation, old T- → Wave mapping)
- analysis/ (implementation-task-with-description-by-priority.txt, user-journeys/ perf/webhook/etc, next-gen-features/)
- analysis-3.0/NEXT-PRIORITIES.md (explicit defer note + Wave 3 conditional)

**Priority value (1-5):** 2 (explicitly post-PH per 2.0 + user's hold; only if metrics justify vs doubling down on personality).

**Why this item:**  
2.0/07 "Wave 3: Defer 30d". 05 "Defer Wave 3 until 30 days post-PH metrics." Prevents scope creep that fights v1 personality.

**Other remarks:**  
After release, review c) metrics (PR trigger adoption, time savings) + d) early agent feedback. Revisit in 30d. Do not start now.

---

## Summary Recommendations Before Release (v1.0 / PH / cloud)
- **Must (priority 5):** Items 5 (tests/gates), 6 (runbook execution + ops checklist), 1 (runner if time allows), core c) polish from Item 3 if not fully covered by current W2-2.
- **High (4):** Item 2 (b) UX + bundle, Item 4 (d MVP slice for demo value), Item 7 (b) journeys.
- **Medium (3):** Item 1 (W2-6), Item 3 (if Azure/batch gaps remain).
- **Low (2):** Item 8 (Wave 3 only post-metrics).
- **Do not (1 or lower):** Mobile/omnichannel (explicit 2.0 park), W2-4/5 per hold until after a/c.

**General remarks:**  
- Always filter through analysis-2.0/01 personality + 07 decision checklist (Strategy A recommended).
- After each item: run unit + integration, update quarantine, add to CHANGELOG.
- Update this todo.md and analysis-3.0/ as you complete.
- Hosting question from 2.0/07 still open: self-host/cloud/both affects W2-1 execution priority.
- Demo target (dogfood vs stub) and commercial timing also open from checklist.

**Next after this todo:** Pick Item 5 or 6 (quality + ops are blockers). Then decide on d) slice vs more b).

This positions you for a solid v1.0 with personality intact and user's a-d sequence respected. Good luck with the push! 

(End of analysis-4.0/todo.md — created based on completed work in this session.)
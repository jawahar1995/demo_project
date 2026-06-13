# Analysis 6.0 - Feature map and improvement opportunities

> **Scope.** Product, architecture, workflow, functionality, and UI/UX
> improvements derived from `market-comparison-score.md`, the current app
> surface, and backend-to-frontend exposure review.
>
> **Prepared:** 2026-06-13
>
> **Intent.** This document is a planning map, not a committed delivery
> roadmap. Each item explains why the feature matters to users, what it should
> do, and a practical implementation approach.

---

## 1. Public Interactive Demo

Greenlight's highest-leverage marketing improvement is a real interactive demo
that visitors can experience before signing up. The product sells trust in
AI-assisted QA, and trust is much easier to build by showing an execution
timeline, screenshots, AI summaries, and a generated test plan than by asking
users to read feature claims. A visible demo also helps Greenlight compete with
larger vendors that have stronger brand recognition.

The demo should show a replayed end-to-end test run with the same concepts users
see inside the application: project, plan, running cases, failed step, screenshot,
AI diagnosis, visual diff, and downloadable report. It does not need to run live
infrastructure for anonymous visitors. A carefully curated deterministic replay
will be faster, safer, cheaper, and more reliable.

Best implementation approach: create a static demo fixture based on a successful
or intentionally failed Greenlight run, then render it through the existing
execution/timeline components in read-only mode. Keep the first viewport focused
on the product itself. Add one CTA to create an account after the user has seen
the value. Avoid a generic carousel; the demo should feel like using the app.

---

## 2. Visual Baseline UX

Visual regression is one of Greenlight's weaker competitive areas compared with
Applitools, Mabl, Percy, and BrowserStack. The backend and frontend already have
visual baseline pieces, but the experience should become more confident and
review-oriented. Buyers evaluating visual testing need to understand exactly
what changed, whether the change is meaningful, and how baseline approval is
controlled.

The feature should support baseline history, side-by-side and overlay diff
views, approval/rejection with audit trail, threshold tuning, ignored regions,
and clear linkage from a failed visual assertion to the exact test case and
step. Users should be able to answer three questions quickly: what changed, why
did Greenlight flag it, and what should I do next?

Best implementation approach: evolve the existing `VisualBaselinesPanel` and
`VisualDiffPanel` rather than building a separate visual testing product. Start
with better review flow and history, then add threshold/region controls. Store
baseline decisions as auditable events. Keep advanced controls collapsed so the
default flow remains simple: compare, approve, reject, or open related run.

---

## 3. Enterprise SAML Settings UI

The backend supports SAML SSO routes, but the admin-facing configuration is not
exposed in the app. This leaves a valuable enterprise capability hidden. For
larger teams, SAML is not just a convenience feature; it is often a procurement
requirement before a QA tool can be adopted for real internal applications.

The UI should let organization owners/admins configure IdP SSO URL, IdP
certificate, default role, optional group-to-role mapping, metadata URL, ACS URL,
and a test-login/check-configuration flow. It should also show whether SAML is
enabled, when it was last updated, and any recent SSO failures. The admin should
never need to edit Mongo documents or environment internals to enable SAML.

Best implementation approach: add SAML settings under Settings -> Organization
or a new Trust/Security section. Introduce backend endpoints for reading and
updating an org's SAML settings rather than relying on direct database shape.
Validate certificate format server-side, redact secrets in responses, and add an
explicit "copy metadata URL" affordance. Ship first as admin-only and
organization-scoped.

---

## 4. Extension Recording Center

Greenlight has a Chrome extension recording backend and an extension auth page,
but the web app does not yet give users a full recording management experience.
This makes the recorder feel like an external utility instead of a native part
of test creation. For users who prefer showing the app what to test instead of
describing it in natural language, recorder workflows can be one of the fastest
paths to first useful coverage.

The recording center should show active recordings, unfinalized recordings,
finalized recordings, associated project/plan/case, event count, last update,
finalization status, and links to created test cases. Users should be able to
retry finalization, delete stale recordings, inspect sanitized captured steps,
and jump directly to the generated case in the plan.

Best implementation approach: add a project-level "Recordings" panel or tab
backed by new list/delete/retry endpoints for recordings. The existing extension
lifecycle endpoints can remain extension-oriented, while the app gets safe
read-management APIs. Highlight newly finalized cases in the plan view through a
query parameter or local navigation state.

---

## 5. First Green Run Checklist

Onboarding is strongest when the product guides a user to the first moment of
confidence: a real test run with a clear result. Greenlight already has an
onboarding wizard, but stalled users need a persistent, lightweight path back to
activation. A checklist on the dashboard can keep the next useful action visible
without forcing users back through the wizard.

The checklist should focus on a small number of milestones: create or select a
project, generate or import a plan, run the first execution, review a report, and
invite a teammate or connect CI. It should be dismissible, remember progress,
and adapt to the user's current state. For example, a user with a project but no
executions should see "Run your first test" as the primary action.

Best implementation approach: derive progress from existing project, plan, and
execution APIs where possible, and persist dismissal in user preferences. Keep
the UI compact on the dashboard. Avoid turning it into a tutorial wall; it
should be a product activation instrument with one obvious next click.

---

## 6. Failure Triage Slot

Execution failure is the most important product moment in a QA system. The app
currently has many helpful pieces: failing-step hero, browser-missing banner,
auth failure messages, stopped/empty execution banners, AI fix, screenshots, and
timeline. The risk is that stacked alerts make users work too hard to determine
what matters first.

A single prioritized failure triage slot should summarize the top issue, the
evidence, and the best next action. For example: "Login failed because the
password field was not found", with screenshot, failing selector, likely cause,
and buttons for "Update auth settings", "Open AI fix", or "Inspect timeline".
Secondary warnings can remain available but should not compete visually.

Best implementation approach: create a failure classifier that normalizes
execution state into one primary triage object. It can start in frontend logic
using existing execution data, then move server-side if useful. Replace multiple
top-level banners with a single `ExecutionTriagePanel` that chooses the highest
priority actionable issue.

---

## 7. Change-Driven Testing as Flagship

Analysis 6.0 identifies change-driven PR/commit testing as one of Greenlight's
strongest wedges. The backend and project settings already support GitHub,
Azure, branch rules, manual change testing, and change analyses, but the
workflow should feel more central. Users should see Greenlight as a QA agent
that reacts intelligently to code changes, not only a place where they manually
run test plans.

The feature should make change analysis visible in project overview, CI/CD docs,
execution history, and reports. A user should be able to see which files or
commits triggered a run, which tests were selected, which new tests were
suggested, and what confidence was gained or lost. For PRs, the comment/report
should explain why the selected tests were relevant.

Best implementation approach: elevate the existing "Changes" tab into a
workflow with better empty states, setup checklist, and PR-oriented examples.
Add a project dashboard card that shows latest change analyses and setup status.
Use the existing `change-analyses` endpoint and enrich the UI before expanding
backend scope.

---

## 8. Root Error Boundary

A root React error boundary is a small architecture improvement with large
resilience value. Without it, an unexpected render error in any lazily loaded
page can produce a white screen. For a QA product, this is especially damaging:
the product is judged by its reliability and ability to explain failures.

The existing error boundary component can become the last line of defense for
the whole app. It should show a clear recovery state, a reload button, and enough
context for support/debugging without exposing sensitive data. Page-level query
error boundaries can remain for normal API failures; the root boundary handles
unexpected frontend exceptions.

Best implementation approach: mount the existing `ErrorBoundary` around the app
shell or route tree, then add a small regression test that intentionally throws
inside a route. Keep the fallback visually restrained and consistent with the
app's operational UI.

---

## 9. Security Headers Middleware

Greenlight handles sensitive URLs, screenshots, traces, credentials, and
execution artifacts. Security headers are a low-cost way to reduce browser-side
risk and improve enterprise trust. Even if the app is self-hosted, operators
benefit from secure defaults instead of needing to configure every reverse proxy
correctly.

The middleware should set headers such as `Content-Security-Policy`,
`frame-ancestors`, `X-Content-Type-Options`, `Referrer-Policy`, and HSTS when
served over HTTPS. The CSP should account for the app's known needs, including
Swagger docs, trace viewer assets, and any analytics or payment scripts used in
production.

Best implementation approach: add a FastAPI middleware with environment-aware
configuration. Start with a practical CSP in report-only mode if there is risk
of breaking third-party scripts, then enforce once validated. Document how
self-hosted operators can override or extend headers.

---

## 10. Dogfood Greenlight on Greenlight

The strongest proof for a QA product is using it on itself. Dogfooding
Greenlight against its own staging app improves quality, creates marketable
evidence, and forces the product to handle realistic workflows. It also aligns
testing investment with the product's core promise.

The dogfood suite should cover the money paths: sign up or log in, create a
project, generate a plan, run an execution, inspect the timeline, open AI fix,
accept an invite, and verify billing/docs surfaces. The results should be part
of CI or release checks. Over time, screenshots and reports from these runs can
become public proof assets.

Best implementation approach: create a Greenlight project targeting staging,
seed deterministic test data, and run it from CI using the public API. Start
with a small reliable smoke plan. Publish a sanitized report artifact per
release. Avoid trying to cover every edge case in the first pass; the goal is
confidence and proof.

---

## 11. SSO and Organization Trust Center

Enterprise users need a single place to understand who has access, how access is
controlled, what security features are enabled, and what audit trail exists.
Greenlight already has orgs, roles, invites, API tokens, audit logs, and SSO
building blocks. A trust center would make these capabilities more legible.

The page should summarize organization members, roles, pending invites, SSO
status, audit log, API token posture, retention/storage configuration, and
recent security-relevant events. It should answer the admin's practical
questions: is my org secure, who can run tests, who can see artifacts, and what
changed recently?

Best implementation approach: evolve Settings -> Organization into a richer
Security/Trust section rather than adding too many separate tabs. Use existing
org member, invite, audit, API token, storage, and SAML data. Keep destructive
actions guarded and owner-only.

---

## 12. Template Preview

Starter templates help users get useful tests faster, but users need confidence
before choosing one. The backend already exposes a template detail endpoint, yet
the create-project flow only uses the template list. A preview would help users
understand what will be created before committing.

The preview should show the template's intended app type, modules, groups,
example cases, tags, and any assumptions. This is especially helpful for buyers
evaluating whether Greenlight understands common SaaS workflows such as login,
dashboard, settings, checkout, invitation, or admin flows.

Best implementation approach: call `/project-templates/{template_id}` when a
template is selected in the create project dialog. Render a compact preview in
the dialog, with clear "this will create..." language. Cache loaded previews
client-side to avoid extra network churn.

---

## 13. Recorder to Plan Workflow

The recorder should not end with "recording saved"; it should land the user in
the exact place where the new test can be reviewed, edited, and run. This closes
the loop between extension capture and Greenlight's core plan workflow.

After a recording finalizes, users should see the generated case name, step
count, destination module/group, and a direct link to the case. In the plan view,
the new case should be highlighted briefly. If AI generalization continues in
the background, the UI should show that enrichment is pending and refresh when
complete.

Best implementation approach: extend finalization responses and frontend
navigation conventions. Use query parameters such as `?view=plan&select=case:id`
or existing selection patterns to focus the generated case. Add polling or a
small status badge for AI enrichment if the background patch completes after the
initial response.

---

## 14. Raw Event Debug View

Greenlight's execution timeline is user-friendly, but support and advanced
operators sometimes need the raw event stream. The backend exposes event history,
and exposing it carefully would strengthen the product's explainability and
debuggability.

The raw event view should show ordered events with sequence number, type,
timestamp, payload summary, and optional JSON expansion. It should support
copy/download and filtering by event type. This is not a primary workflow for
most users, so it should live behind an "Advanced" disclosure in the execution
page.

Best implementation approach: add an advanced tab or drawer in
`ExecutionTimelineV2` backed by `/executions/{id}/events-history`. Keep payloads
redacted using existing redaction rules. Add a download option for support
bundles if the data is safe to export.

---

## 15. Remove Legacy Execution Views

Maintaining multiple execution views increases engineering cost and creates user
confusion. If Timeline V2 is now the primary experience, older classic views and
mode toggles should be retired. A QA product benefits from one excellent report
experience more than two partially overlapping ones.

Removing legacy views reduces bundle size, simplifies tests, and gives the team
permission to improve the modern timeline without preserving old layout
contracts. It also makes documentation and screenshots more consistent.

Best implementation approach: confirm Timeline V2 covers all data from the
classic view, remove the classic route/query branch, delete dead components, and
update tests and docs. Do this in a focused PR with screenshots before/after.

---

## 16. Worker and Queue Observability

Self-hosted operators need to know whether Greenlight's execution system is
healthy. The current admin worker panel is a good start, but it can become a
more complete operational surface. This matters because failed or stuck workers
directly undermine test reliability.

The panel should show alive workers, queue depth, oldest queued item, active
executions, worker heartbeat age, parallelism capacity, stuck jobs, recent
failures, and recommended actions. Operators should be able to distinguish
between "no tests are running because nothing is queued" and "tests are stuck
because workers are unhealthy."

Best implementation approach: enrich the existing `/admin/workers` response or
add a companion queue-health endpoint. In the UI, use compact operational cards
and a recent-events table. Avoid destructive controls at first; start with
visibility, then add safe remediation actions such as reconcile or retry.

---

## 17. Pricing and Free-Tier Clarity

Pricing clarity is part of Greenlight's competitive wedge. Analysis 6.0 calls
out transparent pricing as an advantage against quote-led vendors. If the
pricing page has confusing fallbacks or does not clearly show the free/trial
path, that advantage weakens.

The page should clearly explain self-hosted versus hosted value, trial/free
availability, what is included, limits, and how usage maps to cost. If pricing
configuration fails to load, the UI should show a safe loading/error state
rather than a potentially stale hardcoded price.

Best implementation approach: make pricing data fully config-driven with a
strict fallback that avoids showing specific numbers when config is unavailable.
Add a free/trial card if the product promise includes one. Align README,
pricing, and in-app billing language.

---

## 18. Test Coverage Ratchet

The codebase has meaningful backend tests, but frontend coverage and end-to-end
coverage should better match the product promise. Users trust Greenlight to
protect their app; Greenlight should visibly protect itself. A coverage ratchet
also prevents quality from slipping as the UI grows.

The first tests should focus on high-value flows rather than pure coverage
numbers: onboarding, project creation, plan generation, execution detail,
failure triage, billing, org invites, and settings. Component tests can protect
critical UI contracts, while Playwright E2E tests can verify full app behavior.

Best implementation approach: add a frontend coverage threshold at the current
measured baseline, then ratchet upward. Create a small E2E smoke suite with
stable seeded data. Fail CI if new work reduces coverage or breaks the smoke
path. Keep tests deterministic and avoid fragile animation/layout assertions.

---

## 19. Quarantine Burn-Down

Quarantined tests represent parked risk. Some may be stale, but each one weakens
confidence in release quality until it is either fixed, deleted, or replaced.
For a QA product, test quarantine should be visible and actively managed.

The team should track total quarantine count, new quarantines, graduated tests,
and oldest quarantined item. The rule should be simple: the count should not
grow unnoticed, and each release should either reduce the count or explicitly
explain why it did not.

Best implementation approach: add CI reporting for the quarantine map and fail
or warn when it grows. Create a weekly scheduled job for a selected quarantine
bucket. Convert recurring failures into tracked engineering tasks with owners
and expected graduation criteria.

---

## 20. Documentation Reframe

Greenlight's best market position is not simply "AI creates tests." Many
competitors now say that. The sharper message is self-hosted, explainable,
Playwright-native QA with human control, change-driven testing, and auditable
artifacts. Documentation should repeatedly reinforce that positioning.

The docs should help different buyers find their path: developer, QA lead,
self-hosted operator, security/admin, and product evaluator. Each path should
include setup, first run, common workflows, troubleshooting, and proof of value.
Docs should also explain the trust model: what data is stored, where screenshots
go, how credentials are protected, how AI is used, and how users stay in control.

Best implementation approach: reorganize docs around workflows and roles rather
than only features. Add "Why Greenlight" pages for self-hosting, auditability,
change-driven testing, and human-in-the-loop execution. Link product screens to
the relevant docs from empty states and settings panels.

---

## Suggested priority sequence

1. Public Interactive Demo
2. First Green Run Checklist
3. Failure Triage Slot
4. Visual Baseline UX
5. Enterprise SAML Settings UI
6. Extension Recording Center
7. Change-Driven Testing as Flagship
8. Root Error Boundary
9. Security Headers Middleware
10. Dogfood Greenlight on Greenlight

The first seven improve adoption and product value. The next three harden trust,
quality, and reliability. Together they strengthen Greenlight's clearest
position: an explainable, self-hostable QA agent that teams can trust with real
applications.

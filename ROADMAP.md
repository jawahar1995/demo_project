# Greenlight — Roadmap

> **Single source of truth** for what we're shipping, in what order,
> and what we've explicitly decided **not** to build. Consolidates the
> open backlog from `CHANGELOG.md`, `docs/test_triage.md`,
> `docs/competitive_landscape.md`, `SECURITY.md`, and
> `LICENSE-COMMERCIAL.md`, plus the 6 P0 pre-public-launch blockers
> previously tracked only in chat memory.
>
> Source docs are preserved as-is — this file is the canonical index;
> the others remain the long-form narrative.
>
> **Last updated:** 2026-02 (Phase 9.3 close + consolidation pass)

## Legend

| Effort | Meaning |
|---|---|
| **XS** | <2 hours |
| **S** | <1 day, single PR |
| **M** | 2–5 days, single contributor |
| **L** | 1–3 weeks, may need design or new tests |
| **XL** | >3 weeks or cross-cutting |

| Status | Meaning |
|---|---|
| 🔴 P0 | pre-public-launch blocker |
| 🔵 In flight | being worked on right now |
| 🟡 Queued | next-up, designed |
| ⚪ Scoped | written down, not yet designed |
| ✅ Done | landed (will graduate to CHANGELOG) |

---

## P0 — Pre-public-launch blockers

These **must** land before the source goes public and before the
first external evaluation user is invited. Each one is a sharp edge
sitting in plain sight today.

v1.4.0 update: production now fails closed for the shipped admin passwords.
`GREENLIGHT_ENV=production` refuses to boot while `ADMIN_PASSWORD` is
`QassistAdmin!2026` or `change-me-strong`; operators still need to set a fresh
value before first production boot.

| # | Item | Why it blocks launch | Effort | Status |
|---|---|---|---|---|
| 1 | **Rotate the bootstrap `ADMIN_PASSWORD` before going public** *(deferred — manual rotation by deploy operator)* | The repo ships with a documented dev password (`QassistAdmin!2026`); any preview ever publicly reachable is one curl away from full takeover. The Phase B1 sweep added a **Pre-deployment checklist** to `SECURITY.md` that surfaces this gate; the actual rotation is operator action — generate via `python -c "import secrets; print(secrets.token_urlsafe(24))"` and set `ADMIN_PASSWORD` before the first production boot. | S | 🔴 |

---

## Now (in flight, next 2-4 weeks)

| Item | Why | Effort | Status |
|---|---|---|---|
| **Graduate remaining quarantined tests** | Phase 4 closed default CI at 0 failed / 0 errors via 243 quarantines (now ~230 after Phase 7.1 graduations). Bucket-A residue (~75) and bucket-G residue (~25) still parked. Each row in `_quarantine_map.json` carries the bug ID. Bug #8 and Bug #10 already shipped — graduate their attached tests. | L | 🔵 |

---

## Next (queued, prioritized)

> **Post-rc3 update (2026-06, Analysis 2.0 + user a–d sequence)**  
> v1.0.0-rc3 shipped Waves 0 (trust/security) + 1 (personality: visual, a11y, billing, agent summary, Docker, marketing polish) per `analysis-2.0/05-implementation-roadmap.md`.  
> Many prior "Next" items graduated (Docker Compose, real screenshots, self-serve Stripe/pricing, integration lane work, template wiring, rate limits, etc. — see CHANGELOG rc3).  
> Current next priorities are reframed by the user's explicit sequence:  
> **a) bug fixes on current product** (ops readiness, maintainability)  
> **b) UI/UX less clutter + minimal steps + feature complete**  
> **c) discovery/plan/test/report/summary on GitHub/Azure commits/PRs (or batches)**  
> **d) chattable Greenlight testing agent/avatar in Microsoft Teams**  
> See the synthesized list + journey details in `analysis-3.0/NEXT-PRIORITIES.md`.  
> Full working spec for the Teams avatar (requirements, architecture, phases, personality guardrails, data model, risks) is in `analysis-3.0/teams-avatar-feature.md`.  
> User hold (plan approval): W2-2 (inbound webhooks) + W2-3 (per-org LLM usage) are okay under c); W2-1 explained in the priorities doc (ops readiness for c/d); defer W2-4 (bundle), W2-5 (PH pack); plan W2-6 (runner extract) subsequently under a). Wave 3 breadth (T-01/03/04...) deferred.  
> 2.0 personality (self-host + explainable + hybrid + sovereign) and "propose not auto" rules remain non-negotiable for all c/d work.

### a) Bug fixes / ops readiness (current product)
- W2-1 Cloud deployment runbook (Mongo Atlas + VM/k8s + S3 + restore drill + health checks) — M. See `analysis-3.0/NEXT-PRIORITIES.md` (a) for the operator journey + why it de-risks c/d. Held pending deeper understanding.
- W2-6 `test_runner.py` → `runner/` extraction completion — L. Plan subsequently (maintainability debt under a).
- Remaining operator checklist items (ADMIN_PASSWORD rotation, SEED_DEMO_USERS=false in prod, key rotations, Resend domain verify) from `analysis-2.0/08-operator-checklist.md` + `SECURITY.md` pre-deployment checklist. These are "bug fixes" for any real deployment.

### b) UI/UX: less clutter, minimal steps, feature complete
- W2-4 Frontend bundle: lazy-load ProjectDetail deps (<250 KB gz target) — S–M. Deferred per current hold. Amplifies all rc3-surfaced features (visual, a11y, agent summary, templates).
- Polish around rc3 surfaces (onboarding/failure-triage journeys from `analysis/user-journeys/`, empty states, discoverability of new visual/a11y/agent cards) to make "first test <5 min" and "clear feedback" feel complete with minimal clicks.

### c) Discovery, testplan, testing, report, summary on commits/PRs (GitHub/Azure DevOps) or batches of PRs
- **W2-2 Inbound webhook handlers (replace 501s — Jira/Linear/GitHub signature verify) — L (okay per hold).** ✅ Implemented + polished. Real handlers + top-level duplicate support, branch_rule smarts, basic Azure DevOps, batch notes. See `analysis-3.0/NEXT-PRIORITIES.md` (c) + journey txt. xfail tests graduated.
- **W2-3 Per-org LLM usage tab (read-only) — M (okay per hold).** Surfaces `llm_usage` (already recorded) for cost/ROI visibility on PR-driven runs. Ties directly to the reporting journey (`analysis/user-journeys/reporting-and-stakeholder-visibility-details.txt`) and 09 "Report" phase. Complements the rc3 billing work and per-project/execution cards.
- Existing (rc3 + prior, Tier A per 2.0/04): CI/CD wizard (GitHub Actions, GitLab, CircleCI, Azure), scheduler, outbound notifications + partial Jira/Linear filing, discovery + NL plan + execution + agent summary (rc3) + PDF/digest. These already support "upon code commit/PR".
- Deferred (per 2.0 + hold): full predictive selection (T-03 / Wave 3), ephemeral webhook catcher for SUT inbound simulation (T-04, the full journey in the webhook txt above).

### d) Greenlight testing agent as chattable person/avatar in Microsoft Teams
- **✅ D1 MVP shipped (2026-06-11)** — inbound chat surface via Teams Outgoing
  Webhook (`POST /api/agent/teams/messages`, HMAC-verified), one-time
  `link GL-XXXXXX` identity binding (Settings → Teams agent), intent router
  (status / report / run / generate plan / usage / projects), propose-then-
  approve gating on run + plan generation, per-user rate limit, full
  `agent_actions` audit trail. See CHANGELOG (Unreleased) + `backend/agent_chat.py`.
  Remaining for D2–D5: proactive posting (needs Azure Bot registration),
  multi-turn discovery refinement, project creation from templates, per-chat
  cost surfacing.
- See the complete working spec: `analysis-3.0/teams-avatar-feature.md`.
- Builds on 09-agentic-vision.md (in analysis-2.0/): discovery/run/failure/report touchpoints, post-run agent summary (already shipped rc3 as first hook), "propose not auto", user-owned storage, existing rate limits + OpenRouter.
- Current foundation: outbound Teams webhooks + "Chat alerts setup wizard" (rc3, notify_service supports legacy + workflows), AgentSummaryCard, W2-2/W2-3 (okay), CI wizard, github_service, llm_usage, RBAC.
- Gaps for full avatar (per user d + 09): inbound conversational surface, chat identity binding + project scoping, multi-turn intent for "test recent PRs / get status+plan+report for dev/staging/prod on a Project / do discovery / create project / suggestions", proactive posting, audit of agent actions.
- Must obey 01-product-personality.md in every response (real Playwright, human edits, explainable root cause + proposed steps, sovereign data, propose-not-auto default, BYO key, rate limits, team RBAC).
- Phases and risks detailed in the spec. Hold broader Wave 2 items that don't directly enable this (W2-4/5); use the okay c pieces (W2-2/3) + rc3 agent hooks as the base.

(The original pre-rc3 Next table below is retained for historical items still relevant or not yet re-evaluated.)

| Item | Why | Effort | Status |
|---|---|---|---|
| Replace webhook `501`s with real inbound handlers (Jira / Linear / GitHub) | The three top-level `/api/integrations/{jira,linear}/webhook` and `/api/github/webhook/{id}` routes return `501 Not Implemented`. Need signature-verified handlers + issue→execution mapping + comment-back loop. Graduates 8 xfailed tests. | L | ⚪ |
| Self-serve commercial license tier (pricing page + Stripe link) | Today commercial is "email us" — friction we should eat. Even a single visible price tier converts higher than "Contact Sales" per Mabl/Functionize counter-example. New `/pricing` + Stripe Checkout integration. Pairs with P0 #4 (real licensing@ address). | M | ⚪ |
| Finish `test_runner.py` → `runner/` extraction | 847 LOC mid-refactor. Half the runner already lives in `backend/runner/{worker,dispatcher,step_executor,…}.py`. Remainder is legacy step handlers + module-level state. | L | ⚪ |
| Split `backend/plan_orchestrator.py` (1,200+ LOC) | Phases (inventory → understanding → areas → cases) each ~200-300 LOC. Today one file with shared mutable state — each could be its own module under `backend/plan/`. | M | ⚪ |
| `tests/integration` tier wired into CI | Directory exists; nothing runs there yet. Move 30-40 HTTP-loop tests over and gate on `pytest -m integration`. Pre-cursor to the Now-row split. | M | ⚪ |
| Frontend bundle audit + code-splitting on heavy pages | `ProjectDetail.jsx` (1,256 LOC) pulls recharts + codemirror + react-flow on initial load — even users on `/login` pay for the bytes. Target: initial-bundle entry <250 KB gzipped; lazy-load ProjectDetail deps. | S–M | ⚪ |
| Zod coverage on the remaining frontend forms | `zod` + `react-hook-form` are already deps; only ~5 forms wired. Cover Create Project, Settings, Environments, Datasets. | M | ⚪ |
| Real product screenshots in `docs/screenshots/` + README | README currently has only a Mermaid diagram + a license badge. Capture: landing, dashboard, plan canvas, execution timeline, failure clusters. | S | ⚪ |
| Docker Compose for local dev | Mongo + backend + frontend + Playwright in one `docker compose up`. Today quick-start needs the user to install Mongo separately. | M | ⚪ |
| Per-org billing page (read-only first) | Surface OpenRouter spend per org/project. Backend already records `llm_usage` per request. Needs Settings → Usage tab. | M | ⚪ |
| Replace `axios` with `fetch` + thin retry wrapper | Removes ~80 KB from the JS bundle. `fetch` is universal now. | S | ⚪ |

---

## Later (nice-to-have, no design yet)

| Item | Why |
|---|---|
| **Coordinated `fastapi 0.110 → 0.115+` + `starlette 0.37 → 0.47+` upgrade** | Three remaining `pip-audit` CVEs (PYSEC-2026-161, CVE-2024-47874, CVE-2025-54121) all live in `starlette 0.37.2`. FastAPI 0.110 pins `starlette<0.38`, so the bump must be coordinated. Worth doing alongside the next FastAPI minor cycle anyway. |
| **Replace CRA with Vite** *(promoted from low-priority on 2026-05-30 — frontend audit surfaced 12 high-severity CVEs all rooted in `react-scripts` transitive deps; none patchable without leaving CRA)* | CRA is in maintenance mode; cold builds are slow; the dep tree is unfixable. |
| Compressed Gantt minimap in the sticky toolbar (clickable jump-scroll over the new vertical timeline) | The new vertical timeline lost the "aerial view" the v1 Gantt provided. A 24px-tall mini-Gantt across the sticky toolbar gives users back fast `seek` over long runs without sacrificing the single-column reading axis. Deferred from Phase 10 v1 per user choice. |
| Multi-LLM provider fallback (OpenAI direct + Anthropic direct as backups to OpenRouter) | OpenRouter outage hits us hardest right now. |
| Per-step screenshot diffing UI | Backend has `visual_assertions.py`; UI surface is a stub. |
| TypeScript everywhere in `frontend/src/` | Today only `lib/api.ts` + `lib/types.ts` are TS. ~125 JSX files to migrate. |
| Replace CRA with Vite | CRA is in maintenance mode; cold builds are slow. |
| OpenTelemetry traces from runner → Mongo → LLM | Helps cluster slow runs end-to-end. |
| In-app "buy commercial license" flow (Stripe) | Extension of the Next-row pricing-tier item: in-app upgrade with EULA acceptance. |
| GraphQL gateway in front of FastAPI | If/when a 3rd-party wants to embed the runner. |
| Native mobile app (Expo) | Supervisor block was drafted then removed; on hold until web UX is solid. |
| Public benchmark page (Mabl / Testim / Reflect comparison) | Marketing surface. Requires real numbers. |
| Self-host Helm chart | For teams who run k8s in-house. |
| Trim PRD.md iter-history; CHANGELOG is canonical | PRD has 100+ lines of iter-N changelog duplicating CHANGELOG. PRD should hold only the static product intent + architecture. |
| Re-generate plan from prose on populated canvas | "✨ Re-generate from scratch" pill in populated-plan header, reusing Phase 7.4 `NlPlanComposer` in a modal. Parked at user's request. |
| Dedicated demo target app (Vercel/CF-Pages stub) | Phase 8 wizard's "Try demo" points at the live preview today. A purpose-built stub (realistic `/login`, `/dashboard`, `/billing`) turns demo from "Greenlight tests itself" into a richer activation moment. |
| Empty state on `OrgSettingsTab` members table | When the active org is personal-only / has just the user, the members table looks oddly empty. Small "Invite your first teammate →" CTA pointing at the invite form. ~20 LOC. |
| Rename `backend/orgs_admin.py` → `org_management.py` | File now houses invite + lifecycle logic, not just admin. Cosmetic refactor deferred — touches many imports. |
| `/cicd` self-hosted toggle | Dynamically rewrite YAML snippets with user's own domain instead of hardcoded `greenlightyourapp.com`. |
| DB migration to scrub plaintext passwords from pre-v1.26 execution logs | Legacy execution docs may carry plaintext from before the redaction hardening. |
| Landing-page competitor comparison table | Marketing — adapted from `docs/competitive_landscape.md`. |
| Per-execution notification opt-out / custom message templates | Surface on Notifications tab. |
| "Send test routing alert" button on Notifications tab | Fires a fake stuck-case through `compute_routing` so users can dry-run mentions + email. |
| API key validation step (Test connection button next to Resend + other 3rd-party keys) | Phase 7.5 added it for OpenRouter; mirror the pattern for Resend, S3, SAML. |
| Cron schedule input (`schedule_cron` + `croniter`) | Replaces the preset-only schedule picker with full cron. |
| Auto-archive executions older than 30 days (daily cron) | Hot collection has no retention policy today. |
| Multi-browser execution toggle (firefox / webkit) | Runner already supports them via `runner/dispatcher.py`; UI surface is chromium-only. |
| OAuth/SSO support (Google, GitHub) | Deferred — SAML covers enterprise; social would expand top-of-funnel. |
| Live "kill signal" icon next to RUN ON selector | When another tab/user owns the running execution. |
| Admin dashboard widget — top oldest open tickets (already shipped P3 top-5; potential P3 follow-on for "top 3 + priority chips") | Done as Top-5; the priority-chips variant remains parked. |

---

## Won't do (explicit anti-scope)

These have been suggested and rejected with a reason.

| Item | Why not |
|---|---|
| **Vendor lock-in to a single LLM provider** | Greenlight stays provider-agnostic through OpenRouter so users can swap models without forking. |
| **DOM simulation / non-Playwright runner** | The whole pitch is "real Chromium". Faking the browser invalidates every visual assertion and most of the value over Mabl/Testim. |
| **Per-test pricing or seat counts** | Commercial license is per-deployment, not per-test. Per-test forces customers to ration their own QA. |
| **Closed-source / SaaS-only** | The Polyform NC license is non-negotiable. We will not relicense the public source to a stricter no-source license. |
| **Hand-written DSL for tests** | We have one (the `test_plans` JSON shape) and we'll keep evolving it — no separate, parsed, syntax-checked DSL. Keep it as data, let the LLM author it. |
| **Email-only auth (magic link, passwordless)** | Adds Resend dependency to a path that currently doesn't need email. May revisit, but won't replace password auth. |
| **Selling test data** | Project artifacts (screenshots, traces, recordings) stay in the user's Mongo and S3. Greenlight never exfiltrates run output. |

---

## Recently done (graduated to [CHANGELOG.md](CHANGELOG.md))

Items move out of here and into CHANGELOG. Highlights since the
last consolidation:

- **Teams chat agent D1 MVP (2026-06-11)** — inbound conversational surface
  (HMAC-verified Teams outgoing webhook), identity binding, intent router,
  propose-not-auto run/plan approval flow, audit trail + Settings tab.
- **Cross-platform take-control (2026-06-11)** — `WS /ws/control/{id}`
  forwards viewer mouse/keyboard onto the live Playwright page (captcha/OTP
  human-in-the-loop) with a ~3 fps frame stream; `LiveBrowserViewer` Take
  Control button is now real. No VNC/xvfb required.
- **PR-trigger path fixes (2026-06-11)** — GitHub per-project webhook no
  longer 401s real deliveries; PR-triggered executions are actually enqueued
  to the worker queue; Azure DevOps webhook is publicly routable with
  mandatory secret verification. Also fixed the missing `api.post`
  passthrough that silently broke stream-token minting in the frontend.

- **Chunk C2 (scalability + robustness)** — Per-user sliding-window rate limit on `/nl-generate-plan` (Mongo-backed, default 10/min, admin bypass, structured 429 + `Retry-After`); wired the dormant `template_id` field on `create_project` to actually materialize templates (404 on unknown id; null/unset unchanged); split the backend pytest suite into unit + integration lanes — default `pytest` is now the fast unit lane (**177 tests in ~7 s** vs the previous ~12 min for the full lane), CI runs both lanes on every PR. `<NlPlanComposer>` now surfaces 429 banners with a precise countdown. Backend unit lane 0 → 177 passing; Jest 74 → 76 passing.
- **Chunk C1 (UX polish wave)** — Persisted onboarding wizard step on `user_prefs` so users resume mid-flow (`GET`/`PATCH /api/me/onboarding`, global `<ResumeOnboardingBanner>`); added `GET /api/orgs/check-name` + debounced inline duplicate-name warning + live slug preview on the Create Org modal; added `proposed.root_cause` to the Fix-with-AI dry-run response and a Root-cause header in `<AIFixDialog>` (LLM prompt updated to emit a 1-2 sentence cause, server trims + caps at 240 chars). Backend 504 → 520 passing, Jest 59 → 71 passing.
- **Chunk B2 (final cleanup + DRY action registry)** — Promoted `ACTION_REGISTRY` to a single shared module (`backend/action_registry.py`) so the NL system prompt and the server-side validator can never drift; added 5 regression tests guarding the registry/executor/prompt invariants; patched `python-multipart` + `pymongo` CVEs (`pip-audit`: 6 → 3 remaining CVEs, all in `starlette` pending a coordinated FastAPI bump); added the OpenRouter rotation bullet to the SECURITY.md pre-deployment checklist; refreshed README with Phase 10 screenshots + the `SEED_DEMO_USERS` note + a Status section.
- **Chunk B1 (pre-public-launch P0 sweep)** — Replaced placeholder `security@…` / `licensing@…` addresses, gated default test-user seeding behind `SEED_DEMO_USERS` (production-safe default), tightened `NL_PLAN_SYSTEM` prompt + introduced `ACTION_REGISTRY` server-side validation (422 with coordinates on invalid steps), added `SECURITY.md` *Production email delivery* + *Pre-deployment checklist* sections. Admin password rotation stays as the one remaining P0 — operator action via checklist.
- **Phase 10.3 + 10.4** — Interleaved timeline polish: 6-chip URL-backed filter toolbar, sticky toolbar w/ jump-to-first-failure + jump-to-live pills, Phase 7.5 request-id chip, IntersectionObserver lazy-loaded screenshots, in-app DOM time-travel trace viewer button, `?classic=1` deprecation banner with v1.55 sunset.
- **Phase 10.1 + 10.2** — Interleaved execution timeline foundation: `GET /api/executions/{id}/timeline` paginated replay endpoint, SSE `?since=` alias, new `<ExecutionTimelineV2>` single-column vertical timeline as the default view, `?classic=1` fallback toggle preserves the v1 Gantt + replay UI.
- **Phase 9.4** — Org admin polish: transfer-ownership endpoint + modal (Linear-style type-to-confirm), leave-org UI affordance, "Recent activity" audit widget (30 s polling), past-invites collapse, daily abandoned-invite cron flipping pending+expired → expired.
- **Phase 9.3** — Resend invite emails (polished HTML) + per-invite copy-link fallback + soft-failure UX. Live Resend send proven via `delivered@resend.dev`.
- **Phase 9.2** — Frontend org UI primitives: `OrgSwitcher`, `CreateOrgModal`, `OrgSettingsTab`, `/accept-invite` landing page, org-aware refetch via `useApiRequest`.
- **Phase 9.1.5** — Closed 44 cross-org data leaks across plan / execution / environment / project-detail / integrations surfaces. 44-case scoping regression suite.
- **Phase 9.1** — Org lifecycle routes (`POST /api/orgs`, `DELETE`, `leave`), personal-org bootstrap, invite/accept E2E. 8 acceptance tests.
- **Phase 8.1** — Replay-onboarding navigation fix + wizard worker-crash defensive shim in `runner/step_executor._target_label`.
- **Phase 8** — 2-minute onboarding wizard (URL → Auth → Flows → Run).
- **Phase 7.5** — Request-ID middleware + `X-Request-ID` propagation through queue + OpenRouter "Test connection" probe + credits pill mirror on Settings.
- **Phase 7.4** — NL → Plan composer (preview + commit, byte-identical commit avoids LLM re-roll).
- **Phase 7.3** — `useApiRequest` hook, `FailingStepHero`, `LiveStatusPill`, executions list filters, Bug #8 final closure on `/projects/:id/plan`.
- **Phase 7.2** — Honest `/projects` UX (skeletons, search, sort, distinct error vs empty states), `QueryErrorBoundary`, cursor pagination, Bug #8 forensics middleware.
- **Phase 7.1** — Bug #10 fix (60 s → 1-2 s on 299 projects), Bug #8 universal `serialize_mongo()` helper, Bug #11 (`/api/admin/workers` 500 → 200), 21 compound DB indexes.
- **Phase 4** — Test-suite green pass: default CI 0 failed / 0 errors, 243 quarantined with documented reasons.

Older releases (`v1.40`–`v1.53`) all live in [CHANGELOG.md](CHANGELOG.md).

---

## Process notes

- Items move **P0 → Now → Next → Later → Done** as priority shifts.
  Done items graduate to `CHANGELOG.md` and leave this file.
- **P0** is reserved strictly for pre-public-launch blockers. Items
  leave P0 only when shipped — **never** by demotion to Now.
- Anything in **Won't do** can be revived, but only with a written
  reason that addresses the original rejection rationale.
- This file should stay under ~500 lines. If it grows past that,
  **Later** gets pruned first.
- Source long-form docs preserved: see `CHANGELOG.md`,
  `docs/test_triage.md`, `docs/competitive_landscape.md`,
  `SECURITY.md`, `LICENSE-COMMERCIAL.md`.

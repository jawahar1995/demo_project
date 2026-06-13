# Analysis 5.0 — Prioritized task list

> Execution tracker for the priorities derived in
> [market-research.md](market-research.md) §6. Ordered for one-by-one
> completion: P0 (protect the ability to sell) → P1 (make the lead
> visible) → P2 (complete the new pillars) → P3 (engineering health) →
> P4 (forward bets).
>
> **Owner legend** — `Claude`: completable autonomously in this repo
> (code/docs/tests, verified locally). `You`: requires operator/business
> action outside the repo (cloud accounts, tenants, recordings, spend).
> `Shared`: Claude prepares everything; you execute the external part.
>
> **Last updated:** 2026-06-11

## P0 — Protect the ability to sell

| # | Task | Area | Owner | Effort | Status | Notes |
|---|---|---|---|:--:|:--:|---|
| 1 | Execute W2-1 cloud deployment runbook (Atlas, VM/k8s, S3, health checks, restore drill, `ADMIN_PASSWORD` rotation, `SEED_DEMO_USERS=false`) | Deployment / Ops | **You** (Claude preps configs/scripts) | L | ☐ | Runbook: `analysis-3.0/w2-1-cloud-deployment-runbook.md`. Needs cloud accounts, billing, DNS, secrets — operator-only by design. |
| 2 | End-to-end verification of v1.1.0 on staging (push→change-test→report, chat approve flow, take-control, vision heal, priority queue under load) | QA / Trust | **Shared** | M–L | ☐ | Claude can pre-verify locally (local Mongo + simulated webhooks); the real pass needs the deployed instance, a real GitHub repo, a Teams tenant, an OpenRouter key. |
| 3 | Security pass: `fastapi 0.110→0.115` + `starlette` bump (clears 3 pip-audit CVEs), Teams-agent threat-model doc, uniform webhook secret enforcement audit, SECURITY.md checklist refresh for new routes | Security | **Claude** | M | ☑ 2026-06-11 | Pins aligned to tested versions (fastapi 0.136.1, starlette 1.0.1, PyJWT 2.13.0, motor 3.7.1, pymongo 4.17.0, uvicorn 0.47) — **pip-audit: 0 vulnerabilities** (was 6+). Fixed Jira/Linear auth bypass (verification was skippable by omitting the secret; unknown-issue probes now always 401). Link-code brute-force guard (5/10min) + optional `AGENT_ACTIONS_TTL_DAYS`. SECURITY.md: agent threat model + 3 new checklist items. Full lane 278/278 on the patched stack. |

## P1 — Make the lead visible

| # | Task | Area | Owner | Effort | Status | Notes |
|---|---|---|---|:--:|:--:|---|
| 4a | Landing: "tests what changed" 4th wedge, comparison rows for chat/take-over/change-testing, honest-limitations footnote, demo-video embed slot | Marketing | **Claude** | S | ☑ 2026-06-11 | 4th wedge + "Tests the diff" comparison row shipped (footnote already present; ProductTour section is the video slot). |
| 4b | Record the 60–90s demo video (push → analysis → run → Teams report → take-control) | Marketing | **You** (Claude writes the shot script) | S–M | ☐ | Needs a running deployment + screen recording; Gate D asset. |
| 5 | Pricing: "PRO runs jump the queue" bullet, priority-support line, managed-cloud waitlist email capture | Pricing | **Claude** | S | ☑ 2026-06-11 | Bullets + `POST /api/waitlist` (validated, per-IP rate-limited, idempotent) + `<CloudWaitlist>` on /pricing. |
| 6 | Docs for v1.1.0: Teams agent setup, commit-testing setup, environments/roles, vision model, pool env knobs; README features + architecture diagram refresh | Documentation | **Claude** | M | ☑ 2026-06-11 | `docs/teams-agent.md`, `docs/commit-testing.md`, `docs/environments-and-roles.md`, `docs/vision-ai.md`, `docs/scaling.md` + README features refresh. |

## P2 — Complete the new pillars

| # | Task | Area | Owner | Effort | Status | Notes |
|---|---|---|---|:--:|:--:|---|
| 7 | "Changes" tab in ProjectDetail surfacing `GET /change-analyses` (summary, impacted areas, risk, linked execution) | UX / Feature | **Claude** | S–M | ☑ 2026-06-11 | `ChangeAnalysesView.jsx` + tab between Executions and Discovery. |
| 8 | Teams agent D2: proactive posting via Azure Bot Framework (run-finished posts to the requesting thread, adaptive-card approvals) | Feature | **Shared** | L | ◐ code ☑ 2026-06-11 | Code half done: `agent_bot.py` (BF JWT validation, connector client, conversation refs, approval + run-finished Adaptive Cards), `POST /api/agent/teams/bot`, `agent_thread` stamping → dispatcher posts results back to the requesting thread. 30 unit tests; lane 308/308. **Remaining (you):** register the Azure Bot (App ID/secret → `MICROSOFT_APP_ID`/`MICROSOFT_APP_PASSWORD`), enable the Teams channel, install `docs/teams-app-manifest/` — needs the deployed HTTPS endpoint from #1. Setup: `docs/teams-agent.md`. |
| 9 | W2-4 bundle: route-level code splitting, lazy-load ProjectDetail deps, <250 KB gz initial target | UX / Perf | **Claude** | M | ☑ 2026-06-11 | Entry bundle **485.9 → 107.6 KB gz** (every page + both shells lazy via `lazyRetry`, auto-reload on post-deploy chunk miss). 35 route chunks; recharts/workspace code loads only inside the app. Verified: build output, 81/81 jest, Playwright smoke on landing→pricing→login. |
| 10 | Azure DevOps diff parity: PAT-based Git API patch fetch + per-project Azure config UI | Feature | **Claude** (mock-tested) / **You** (live validation) | M | ☐ | Code + mocked tests autonomous; a real Azure org validates it. |

## P3 — Engineering health

| # | Task | Area | Owner | Effort | Status | Notes |
|---|---|---|---|:--:|:--:|---|
| 11 | Fix `test_wave1_billing` event-loop flake + 5 `exhaustive-deps` warnings (strict `CI=true` green) | Bugfix / CI | **Claude** | S | ☑ 2026-06-11 | Root cause: motor bound to first TestClient portal loop → module-scoped lifespan client. Warnings: useCallback + narrowed deps. Backend lane 278/278; strict CI build compiles. |
| 12 | Finish `test_runner.py` → `runner/` extraction (W2-6) + split `plan_orchestrator.py` into `backend/plan/` | Architecture / Cleanup | **Claude** | L | ☐ | **Complex** — highest regression risk in the list; do behind the full test lanes, in small commits. |
| 13 | CRA → Vite migration | Architecture / Security | **Claude** | L | ☐ | **Complex** — build config, jest strategy, env-var prefix changes, craco plugin replacement; clears 12 unfixable CVEs. |
| 14 | Quarantine burn-down + `tests/integration` lane in CI; integration tests for change-testing, Teams agent, env/role merge | Tests | **Shared** | M–L | ☐ | Claude writes tests + CI wiring; needs a local/CI Mongo to actually run the lane (you provide or approve docker). |

## P4 — Forward bets (sequenced after the above)

| # | Task | Area | Owner | Effort | Status | Notes |
|---|---|---|---|:--:|:--:|---|
| 15 | Visual regression baselines: region-ignore masks, anti-flake thresholds, baseline management UI | Feature | **Claude** | L | ☐ | Parity play vs Mabl — wedges shipped first. |
| 16 | Take-control across dedicated worker pods (CDP endpoint sharing) | Architecture | **Claude** | L | ☐ | **Complex**; only matters once multi-pod deploys exist (post-#1). |
| 17 | Cron schedule UI (`schedule_cron` + `croniter`) | UX | **Claude** | S–M | ☐ | Infra exists; quick-ish win when reached. |
| 18 | HA / Helm chart / SOC2 readiness narrative | Enterprise | **Shared** | XL | ☐ | Trigger: managed-cloud waitlist (item 5) shows enterprise pull. SOC2 is a business process, not code. |
| 19 | Slack inbound agent (parity with Teams) | Feature | **Claude** | M | ☐ | After D2 proves the proactive pattern. |
| 20 | Mobile (Appium) | — | — | — | ✋ parked | "Won't do" v1 stands; re-open only on a paying enterprise requirement. |

---

## Ownership summary

- **Claude can complete autonomously (quick wins, S–M):** 4a, 5, 6, 7, 11 — and when reached: 17.
- **Claude can complete autonomously (substantial, M–L):** 3, 9, 10, 15, 19.
- **Complex items (Claude-led, multi-session, elevated regression risk):** 8 (code half), 12, 13, 14, 16.
- **You must do (outside-the-repo actions):** 1 (cloud accounts/secrets/restore drill), 4b (video recording), 8 (Azure Bot registration + Teams install), 2 (real-tenant E2E sign-off), 18 (SOC2/business), plus standing operator items (ADMIN_PASSWORD rotation, key rotations, Resend domain verify).

## Process

- Work top-to-bottom; an item only moves to ☑ when verified (tests green,
  or operator confirms the external action).
- Anything that changes scope lands here first, then in `ROADMAP.md` on
  completion (which remains the repo-wide source of truth).

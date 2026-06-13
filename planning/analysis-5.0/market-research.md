# Analysis 5.0 — Market research & competitive position (post-v1.1.0)

> **Scope.** Re-scores Greenlight against the same six competitors and the
> same 25-criterion methodology as `docs/scoring_matrix.md` (rc1 baseline)
> and `planning/analysis-2.0/02-competitive-position.md`, updated for
> everything shipped through **v1.1.0 (2026-06-11)** — Teams chat agent D1,
> cross-platform take-control, change-driven testing, vision-grounded heal,
> environments/multi-role wiring, autoscaling workers + warm browser pool,
> PRO queue priority. Adds three new criteria for capabilities the original
> matrix never anticipated. Competitor columns inherit from
> `docs/competitive_landscape.md` (refreshed 2026-05-29) — they are
> **directional, not audited**; re-validate before publishing numbers.
>
> **Date:** 2026-06-11 · **Author:** analysis pass over v1.1.0 codebase

---

## 1. Executive summary

Greenlight enters v1.1.0 with a **feature-lead position it did not have at
rc1**: three capabilities no competitor in the set ships at all
(conversational testing in Teams, human take-over mid-run, diff-aware
change testing), layered on the existing trust wedge (self-host, source
available, published pricing, explainable healing).

- **Updated score: Greenlight ~224/280** (200/250 on the legacy 25
  criteria + 24/30 on the three new ones). Nearest competitor:
  **Mabl ~164/280**. The gap widened from +33 (rc1) to **+60**.
- **The lead is real but invisible.** Almost all of it is product; almost
  none of it is distribution. Mabl scores 9/10 on brand/marketing;
  Greenlight scores ~5. Nobody knows we exist, and nothing is deployed
  for a stranger to try.
- **The strategic risk has inverted.** At rc1 the risk was "not enough
  product to compete." At v1.1.0 the risk is **unrealized value**:
  un-marketed differentiators, an unexecuted cloud runbook, and flagship
  features verified by unit tests but never end-to-end on real infra.

**One-line strategy:** stop widening the feature gap; spend the next
cycle making the existing gap *visible* (marketing, docs, demo),
*sellable* (deployed cloud, gates A–E), and *trustworthy* (E2E
verification of v1.1.0 on staging).

---

## 2. Platform capability inventory (v1.1.0, audited against code)

What we actually ship today — every claim has a file behind it:

| Pillar | Capability | Where |
|---|---|---|
| Author | URL → multi-surface crawl → structured plan (5-phase LLM, observable progress) | `plan_orchestrator.py`, `journey_crawler.py` |
| Author | NL → plan composer, templates, Chrome MV3 recorder | `NlPlanComposer`, `project_templates.py`, `extension/` |
| **Author (new)** | **Change-driven testing**: commit/PR/range diff → LLM impact analysis → targeted plan append → run on branch-matched env, with audit trail | `change_analysis.py`, `github_service.py`, `change_analyses` collection |
| Execute | Real Playwright; chromium/firefox/webkit matrix; wave scheduler with dependency DAG | `runner/dispatcher.py` |
| **Execute (new)** | Autoscaling in-process worker pool (1..3), PRO-priority queue claims, warm Chromium sandbox pool | `runner/queue.py` (`WorkerPoolManager`), `runner/browser_pool.py` |
| **Execute (new)** | Environments + multi-role credentials honored per run ("As role" picker) | `runner/environment.py` |
| Heal | Semantic recovery → AI selector heal → full regen, with root-cause explanation | `runner/self_heal.py`, `ai_case_editor.py` |
| **Heal (new)** | **Vision-grounded**: failure screenshots attached, routed to a vision-capable model; `vision_model` setting; vision-first model picker | `llm_service.py` (`images=`), Settings → AI |
| Watch | SSE timeline V2, live screenshot stream | `ExecutionTimelineV2`, `/ws/screenshots` |
| **Watch (new)** | **Take-control**: viewer mouse/keyboard forwarded onto the live page, any OS, no VNC — captcha/OTP/manual checks mid-run | `runner/live_control.py`, `/ws/control` |
| Report | Agent summary (release-ready verdict), PDF, failure clusters, PR comments + check runs, Slack/Teams/Discord/email | `agent_summary_service.py`, `notify_service.py` |
| **Chat (new)** | **Teams agent D1**: status / report / run / generate-plan / usage / **test pr N / test last N commits** — propose-then-approve, audited, rate-limited | `agent_chat.py`, `routes/agent_teams.py` |
| Platform | Orgs/RBAC/invites, SAML, Stripe self-serve (seats×projects), LLM usage ledger, datasets (CSV/XLSX + in-app grid editor), API tokens | Phase 9.x, `routes/billing.py`, `datasets_service.py` |

Honest gaps (unchanged or only partially closed): visual regression is
pixel-diff with a basic UI (no ML baselines), a11y audit is surfaced but
shallow, no native mobile, no managed cloud yet, scheduler has infra but
preset-only UI, Azure DevOps inbound is basic (no PAT-based diff fetch).

---

## 3. Updated scorecard

Methodology identical to `docs/scoring_matrix.md`: 0–10 per criterion.
Legacy 25 criteria first (Greenlight column updated for v1.1.0; Δ vs the
rc1 baseline), then three new criteria scored for everyone.

### 3.1 Legacy criteria (out of 250)

| # | Criterion | **GL v1.1.0** | Δ rc1 | Mabl | Testim | KaneAI | Reflect | Functionize | PW+Copilot | Why the Δ |
|---|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|---|
| 1 | AI plan authoring (NL → plan) | 9 | — | 7 | 5 | 9 | 7 | 8 | 4 | |
| 2 | Real browser execution | 9 | +1 | 9 | 9 | 8 | 8 | 8 | 10 | multi-engine + warm pool + interactive control |
| 3 | Self-healing selectors | 8 | +1 | 9 | 8 | 7 | 6 | 9 | 2 | vision-grounded selector heal narrows CV gap |
| 4 | Self-heal explainability | 10 | — | 4 | 3 | 5 | 4 | 5 | 0 | still category-best |
| 5 | API + browser hybrid | 9 | — | 6 | 5 | 6 | 4 | 6 | 7 | |
| 6 | Auth-aware crawling / auth depth | 8 | +1 | 8 | 7 | 7 | 5 | 8 | 3 | multi-role credentials now actually used by runner |
| 7 | CI/CD integration | 9 | +1 | 8 | 8 | 7 | 7 | 7 | 6 | real inbound webhooks both providers + push-triggered diff testing |
| 8 | Live execution narration | 9 | — | 6 | 5 | 4 | 5 | 5 | 0 | |
| 9 | Failure clustering / bulk fix | 7 | — | 8 | 6 | 5 | 5 | 7 | 1 | |
| 10 | Visual regression | 5 | +2 | 8 | 7 | 5 | 6 | 7 | 5 | rc3 shipped the UI; still pixel-diff only |
| 11 | Accessibility audit | 6 | +2 | 6 | 5 | 4 | 5 | 6 | 6 | rc3 surfaced the audit card |
| 12 | Mobile native testing | 2 | — | 7 | 8 | 9 | 4 | 7 | 6 | parked by design ("Won't do" v1) |
| 13 | Team / org management | 8 | — | 9 | 8 | 8 | 7 | 8 | 0 | |
| 14 | Invite & RBAC | 8 | — | 9 | 9 | 8 | 7 | 8 | 0 | |
| 15 | Onboarding / first-test time | 9 | — | 5 | 5 | 6 | 9 | 6 | 1 | |
| 16 | Documentation quality | 8 | −1 | 7 | 7 | 6 | 7 | 6 | 9 | v1.1.0 features are **undocumented publicly** — debt |
| 17 | Source available | 9 | — | 0 | 0 | 0 | 0 | 0 | 10 | |
| 18 | Self-hosted option | 9 | — | 0 | 0 | 0 | 0 | 0 | 10 | |
| 19 | Pricing transparency | 9 | +1 | 2 | 2 | 3 | 6 | 2 | 10 | self-serve Stripe live, single visible tier |
| 20 | Multi-LLM flexibility | 9 | — | 3 | 3 | 5 | 4 | 4 | 8 | vision-model routing reinforces, capped by OpenRouter dependency |
| 21 | Chrome recorder extension | 7 | — | 8 | 9 | 6 | 7 | 7 | 0 | |
| 22 | Scalability (parallel/sharding) | 9 | +1 | 9 | 8 | 8 | 6 | 8 | 8 | autoscaling pool + priority queue + warm browsers |
| 23 | Observability / tracing | 8 | — | 7 | 6 | 6 | 5 | 6 | 5 | |
| 24 | Brand / marketing maturity | 5 | +1 | 9 | 8 | 7 | 8 | 7 | 10 | landing improved; still no launch, video, or community |
| 25 | Cost per test (perceived) | 9 | — | 4 | 4 | 5 | 6 | 4 | 10 | |
| | **Subtotal /250** | **200** | +11 | 158 | 145 | 148 | 138 | 151 | 130 | |

*(Competitor subtotals shift ±2 from the rc1 doc because criteria 10/11
were re-leveled when Greenlight's UI shipped; treat all competitor columns
as directional.)*

### 3.2 New criteria (out of 30) — the v1.1.0 differentiators

| # | Criterion | **GL** | Mabl | Testim | KaneAI | Reflect | Functionize | PW+Copilot | Notes |
|---|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|---|
| 26 | **Chat-driven testing** (conversational agent in the team's chat tool; propose/approve; reports in-thread) | **8** | 2 | 1 | 3 | 1 | 2 | 3 | GL: Teams outgoing-webhook agent with intents + audit. Competitors: outbound notifications only; KaneAI/Copilot have NL chat *inside their own product/IDE*, not in collab tools. GL loses 2 pts: no proactive posting yet (needs Azure Bot), Teams-only (no Slack inbound). |
| 27 | **Human take-over mid-run** (captcha/OTP/manual checkpoint on the live test browser) | **8** | 2 | 2 | 6 | 5 | 3 | 5 | GL: cross-platform input forwarding, no VNC needed. KaneAI rides LambdaTest's interactive sessions; Reflect's cloud recorder allows interaction at record-time; PW headed mode is manual-by-definition locally. GL loses 2: no automatic captcha *detection*, embedded-worker-only (not across worker pods). |
| 28 | **Change-driven testing** (commit/PR diff → impact analysis → targeted tests → env-matched run) | **8** | 4 | 4 | 3 | 2 | 4 | 4 | GL: full pipeline incl. plan mutation + audit doc. Mabl/Functionize have coverage-based test *selection*; Tricentis impact analysis is SAP-centric; Copilot can reason over diffs only if you drive it. GL loses 2: Azure diff fetch is message-only (no PAT), no per-test impact mapping yet. |
| | **Subtotal /30** | **24** | 8 | 7 | 12 | 8 | 9 | 12 | |

### 3.3 Totals

| | **/280** | vs Greenlight |
|---|---:|---|
| **Greenlight v1.1.0** | **~224** | — |
| Mabl | ~166 | **+58** |
| Functionize | ~160 | +64 |
| KaneAI | ~160 | +64 |
| Testim | ~152 | +72 |
| Reflect | ~146 | +78 |
| Playwright + Copilot | ~142 | +82 (different buyer) |

**Reading.** On paper this is a category lead. Three caveats keep it
honest: (1) competitor columns are May-2026 desk research, not hands-on
audits; (2) criteria are weighted equally — an enterprise buyer weights
mobile + visual ML + SOC2 far higher than our matrix does, which is
exactly where we're weakest; (3) a score is not distribution — Mabl's
9/10 brand converts buyers we never get to talk to.

---

## 4. Personality alignment check

Every v1.1.0 feature against `analysis-2.0/01-product-personality.md`:

| Pillar | v1.1.0 evidence | Verdict |
|---|---|---|
| Real browser truth | Take-control drives the *actual* Playwright page; warm pool is real Chromium, never simulation | ✅ reinforced |
| AI authors, humans edit | Change-testing appends cases to the editable plan; chat agent **proposes, never auto-commits** (approve gate, 10-min expiry) | ✅ reinforced |
| Explainable | `change_analyses` audit ("what we tested for commit X and why"); vision heal still emits root_cause; agent actions audited per chat thread | ✅ reinforced |
| Hybrid API+UI | unchanged | ✅ |
| Sovereign data | Chat state, screenshots, diffs all in the user's Mongo; BYO OpenRouter key incl. vision | ✅ |
| Team-ready, not enterprise-bloated | Multi-role credentials per environment; PRO priority is a *fairness* feature, not a paywall (free still runs) | ✅ |
| Anti-pattern check | No per-test metering introduced (priority ≠ metering); no DSL; no closed-sourcing | ✅ clean |

**Conclusion:** v1.1.0 deepened the personality rather than diluting it.
The marketing story should be told *through* the personality: "the QA
platform you can chat with, take over from, and audit — on your infra."

---

## 5. Where we win / lose / must not fight

**Win (lead, defensible):** explainability (4), trust stack (17/18/19/25),
chat-driven testing (26), take-over (27), change-driven testing (28),
onboarding speed (15), hybrid (5).

**Parity (good enough, don't over-invest):** execution (2), CI/CD (7),
org/RBAC (13/14), scalability (22), recorder (21).

**Lose (acknowledge honestly):** visual ML baselines (10 — the #1 cited
Mabl advantage), mobile (12 — parked by design), brand (24), enterprise
compliance story (SOC2/pen-test attestation — not even a criterion yet,
but the first enterprise deal will ask).

**Must not fight:** device farms, per-test pricing, proprietary DSLs,
closed SaaS-only. All re-confirmed in `ROADMAP.md → Won't do`.

**What competitors will say about v1.1.0 (prep the answers):**

| Attack | Honest response |
|---|---|
| "The chat agent is a webhook hack, not a real bot" | True for D1 — replies only on @mention, no proactive posts. Azure Bot registration is D2; the intent router, approval gate, and audit trail carry over unchanged. |
| "Take-control only works embedded, not at scale" | Correct — it requires the API pod to host the browser. The default deploy shape. Multi-pod take-control is on the roadmap (CDP endpoint sharing). |
| "Change testing will balloon your plan with AI junk" | The append is *proposed* and human-editable, capped by focused instructions, and every analysis records exactly why each case was added. Turn `commit_testing_update_plan` off and it still runs the existing plan. |
| "Vision heal = token costs" | Vision calls fire only on failure paths, are capped (4 images, size limits), logged per-call in the usage ledger, and the model is user-selected. |

---

## 6. Next priorities — ranked for the business

Ordering principle: **(a) protect the ability to sell → (b) make the lead
visible → (c) complete the new pillars → (d) engineering health → (e)
forward bets.** Items are sequenced to be executed one by one, top to
bottom.

### P0 — Protect the ability to sell (deployment, security, verification)

| # | Item | Area | Detail | Business justification |
|---|---|---|---|---|
| 1 | **Execute the W2-1 cloud deployment runbook** | Deployment / Ops | Mongo Atlas + VM/k8s + S3 + health checks, `EMBEDDED_WORKER` shape decision, **restore-from-backup drill** (Gate C exit), operator checklist (rotate `ADMIN_PASSWORD` — the last P0 — `SEED_DEMO_USERS=false`, key rotations). Runbook already written: `analysis-3.0/w2-1-cloud-deployment-runbook.md`. | Every feature built is unrealized value until a stranger can use a secured deployment. SaaS ambition (autoscaling pool, priority queue) is unproven without real infra. This is the single highest-leverage item. |
| 2 | **End-to-end verification of v1.1.0 on staging** | QA / Trust | Run a real project through: push → change analysis → targeted plan → env-matched run → PR comment + Teams report; chat `link` → `test last 3 commits` → approve; take-control during a live run; vision heal on a forced failure; 2 concurrent free + 1 PRO run to watch priority + pool scale-up. Fix what breaks. | The flagship features shipped with unit tests only (integration lane skipped locally). Greenlight's brand *is* trust — shipping unverified differentiators to first users is the fastest way to lose it. Also: we are a QA company; we must QA ourselves. |
| 3 | **Security pass on the new surfaces + CVE debt** | Security | (a) Coordinated `fastapi 0.110→0.115` + `starlette` bump — clears the 3 known pip-audit CVEs; (b) review Teams agent threat model (secret rotation doc, binding-code brute-force guard, audit retention); (c) confirm webhook secret enforcement is uniform (GitHub/Azure/Jira/Linear); (d) re-run the SECURITY.md pre-deployment checklist against the new routes. | The chat agent + public webhooks tripled the unauthenticated surface this month. Pre-public-launch is the cheapest moment to fix posture; post-breach is the most expensive. |

### P1 — Make the lead visible (marketing, pricing, docs)

| # | Item | Area | Detail | Business justification |
|---|---|---|---|---|
| 4 | **Marketing site: "tests what changed" + demo video** | Marketing | Add change-driven testing as a fourth wedge ("Push a commit → Greenlight reads the diff, writes the tests, runs them, reports to your PR and Teams"). Record the Gate-D 60–90s video showing: push → analysis → run → Teams chat report → take-control. Add comparison rows for criteria 26–28. Honest-limitations footnote (visual ML, mobile). | We score 5/10 on brand vs Mabl's 9 — the cheapest score to move. The three unique capabilities are precisely the kind that demo well; an unrecorded demo is a wedge nobody sees. |
| 5 | **Pricing page: sell the new PRO value + managed-cloud waitlist** | Pricing | Keep the single no-sales-call tier (strategic, don't add tiers). Add: "PRO runs jump the queue" bullet (now literally true), "priority support", and a **managed cloud waitlist** email capture (no commitment) to size demand before building multi-tenant cloud. | Queue priority is the first *operational* PRO benefit — it converts better than license-text benefits. The waitlist converts research item #1's deployment into a demand signal at zero engineering cost. |
| 6 | **Documentation for v1.1.0 features** | Docs | Setup guides: Teams agent (outgoing webhook + link code, with screenshots), commit testing (webhook events + toggles), environments/roles, vision model selection, worker/browser pool env knobs. Update README features list + architecture diagram (agent_chat, change_analysis, pools). | Self-serve is the distribution model; an undocumented feature doesn't exist. Doc criterion already slipped (−1) this release. Cheap, high-conversion work. |

### P2 — Complete the new pillars (functionality, UX)

| # | Item | Area | Detail | Business justification |
|---|---|---|---|---|
| 7 | **"Changes" tab in ProjectDetail** | UX / Feature | Surface `GET /projects/{id}/change-analyses`: per commit/PR — summary, impacted areas, risk, plan-updated flag, link to execution. The API exists; there is no UI. | Explainability is pillar #1 and criterion #4 (our 10/10). The audit trail being invisible in-app undercuts the whole "propose, don't surprise" story for PR-driven teams. |
| 8 | **Teams agent D2: proactive posting (Azure Bot registration)** | Feature | Replace/augment outgoing-webhook with a registered bot: run-finished posts back into the thread that requested it, approval buttons as adaptive cards, Slack inbound parity later. Spec already phased in `analysis-3.0/teams-avatar-feature.md`. | Closes the 2-point gap on criterion 26 and completes the conversation loop ("ask → approve → *get told when done*"), which is the wow moment in any demo. |
| 9 | **UI/UX declutter + bundle (user priority b, W2-4)** | UX / Perf | Lazy-load ProjectDetail deps (recharts/codemirror/react-flow) targeting <250 KB gz initial bundle; route-level code splitting; empty states; make visual/a11y/agent cards discoverable. | First-touch performance is onboarding (our 9/10 — protect it). Every marketing click from item #4 lands on this bundle. |
| 10 | **Azure DevOps parity for change testing** | Feature | PAT-based diff fetch (Azure Git API) so Azure pushes get real patches like GitHub; per-project Azure config UI. | Azure DevOps was explicitly in the user's vision; current message-only analysis is the weakest link in criterion 28. Enterprise .NET shops are an underserved segment for AI QA. |

### P3 — Engineering health (bugs, cleanup, tests, architecture)

| # | Item | Area | Detail | Business justification |
|---|---|---|---|---|
| 11 | **Kill the known flake + warning debt** | Bugfix / CI | Fix `test_wave1_billing` event-loop pollution (module-scoped TestClient or lifespan fixture); fix the 5 `react-hooks/exhaustive-deps` warnings so `CI=true` builds pass strict. | A suite with one "known failure" trains everyone to ignore red. Strict CI is table stakes for the open-source contributor funnel we depend on. |
| 12 | **`test_runner.py` → `runner/` extraction (W2-6) + split `plan_orchestrator.py`** | Code cleanup / Architecture | Finish the half-done extraction (847 LOC legacy + module state); split orchestrator phases into `backend/plan/` modules. | Both god-files were touched again this release (env merge, vision heal). Every future feature pays this tax; the extraction halves regression risk for P2 items. |
| 13 | **CRA → Vite migration** | Architecture / Security | react-scripts is unmaintained with 12 high transitive CVEs (none patchable inside CRA); Vite cuts cold builds ~10x. Already promoted in ROADMAP (2026-05-30). | Security debt with a hard ceiling — the only fix is leaving CRA. Do it before the frontend grows another 30 components. |
| 14 | **Quarantine burn-down + integration lane in CI** | Unit tests | ~100 quarantined tests remain (bucket A/G); wire `tests/integration` into CI on release tags (Gate E). Add integration tests for: change-testing pipeline (mocked GitHub), Teams agent flow (mocked HMAC), env/role merge against real Mongo. | The new features' only automated coverage is unit-level; the integration lane is where the v1.1.0 regressions will hide. Gate E blocks the v1.x tag without it. |

### P4 — Forward bets (after the above)

| # | Item | Area | Why it waits |
|---|---|---|---|
| 15 | Visual regression ML-ish baselines (region-ignore, anti-flake masks) | Feature | #1 score drag vs Mabl (5 vs 8) and most-cited gap — but it's a *parity* play, not a wedge; wedges ship first. |
| 16 | Take-control across dedicated worker pods (CDP endpoint sharing) | Architecture | Only matters once multi-pod deployments exist (post item #1 learnings). |
| 17 | Cron schedule UI (`croniter`), per-execution notification templates | UX | Quality-of-life; infra already exists. |
| 18 | Multi-region / HA, Helm chart, SOC2 readiness narrative | Enterprise | Wait for the first enterprise pull; the waitlist (item #5) tells us when. |
| 19 | Slack inbound agent (parity with Teams) | Feature | After D2 proves the proactive pattern. |
| 20 | Mobile (Appium) | — | Stays parked ("Won't do" v1) — re-open only on a paying enterprise requirement. |

---

## 7. Risks & watch items

1. **Desk-research drift** — competitor scores are from May 2026 sources;
   Mabl/KaneAI iterate fast. Re-audit before publishing any public
   comparison (the landing comparison table inherits this risk).
2. **OpenRouter single-point dependency** — vision routing deepens it.
   Multi-provider fallback (ROADMAP "Later") rises in priority if any
   outage hits a demo or a paying user.
3. **The lead invites copying** — chat-driven testing is demo-able by any
   competitor with a quarter of focus. Our durable moats are the trust
   stack (they *can't* self-host) and the audit-everything personality
   (they won't, culturally). Marketing should anchor on those, with the
   new features as proof points rather than the moat itself.
4. **Scoring hubris** — a 224/280 self-score is a planning tool, not a
   sales asset. Externally, claim the three proofs and the trust stack;
   never publish the total.

---

*Cross-references: `docs/competitive_landscape.md` (sources),
`docs/scoring_matrix.md` (rc1 baseline), `planning/analysis-2.0/`
(personality + gates), `planning/analysis-3.0/` (a–d priorities, Teams
spec, W2-1 runbook), `CHANGELOG.md` (v1.1.0).*

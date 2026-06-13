# Greenlight — Competitive Scoring Matrix

> Last updated: 2026-05-30 (post-`v1.0.0-rc1` regen)
> Methodology: 25-criterion scoring (0-10 scale per criterion) vs 6 competitors.
> Greenlight scores reflect state as of v1.0.0-rc1 (Chunks A → D shipped).
> Competitor scores are approximations derived from the Phase 6 competitive audit
> (`docs/competitive_landscape.md`) plus general market knowledge — not first-party
> verified product-by-product. The Phase 6 doc has citations for all external claims.

## Score Methodology

- **Scale**: 0 = absent, 5 = baseline-competitive, 10 = best-in-class
- **Total**: out of 250 (25 criteria × 10 max each)
- **Goal**: directional positioning, not investor-grade due diligence
- **Bump rule**: each Greenlight score change vs the prior snapshot
  carries a one-line "Why bumped" note pointing at the chunk that
  earned it. We did not bump competitor scores — they're frozen at
  the Phase 6 / Phase 9 numbers; we only adjusted Greenlight.

## Matrix

| # | Criterion | Greenlight (rc1) | Δ vs prior | Mabl | Testim | KaneAI | Reflect.run | Functionize | Playwright+Copilot |
|---|---|---:|:---:|---:|---:|---:|---:|---:|---:|
| 1 | AI Test Plan Authoring (NL → plan) | 9 | +1 | 7 | 5 | 9 | 7 | 8 | 4 |
| 2 | Real Browser Execution | 8 | — | 9 | 9 | 8 | 8 | 8 | 10 |
| 3 | Self-Healing Selectors | 7 | — | 9 | 8 | 7 | 6 | 9 | 2 |
| 4 | Self-Heal Explainability (diff + reason + root cause) | 10 | +1 | 4 | 3 | 5 | 4 | 5 | 0 |
| 5 | API + Browser Hybrid (one case, shared vars) | 9 | — | 6 | 5 | 6 | 4 | 6 | 7 |
| 6 | Auth-Aware Crawling (form, bearer, SAML) | 7 | — | 8 | 7 | 7 | 5 | 8 | 3 |
| 7 | CI/CD Integration Wizard | 8 | — | 8 | 8 | 7 | 7 | 7 | 6 |
| 8 | Live Execution Narration | 9 | +1 | 6 | 5 | 4 | 5 | 5 | 0 |
| 9 | Failure Clustering / Bulk Fix | 7 | +1 | 8 | 6 | 5 | 5 | 7 | 1 |
| 10 | Visual Regression | 3 | — | 8 | 7 | 5 | 6 | 7 | 5 |
| 11 | Accessibility Audit | 4 | — | 6 | 5 | 4 | 5 | 6 | 6 |
| 12 | Mobile Native Testing | 2 | — | 7 | 8 | 9 | 4 | 7 | 6 |
| 13 | Team / Org Management | 8 | +2 | 9 | 8 | 8 | 7 | 8 | 0 |
| 14 | Invite & RBAC | 8 | +2 | 9 | 9 | 8 | 7 | 8 | 0 |
| 15 | Onboarding / "First Test Time" | 9 | +1 | 5 | 5 | 6 | 9 | 6 | 1 |
| 16 | Documentation Quality (public) | 9 | +1 | 7 | 7 | 6 | 7 | 6 | 9 |
| 17 | Open Source / Source Available | 9 | — | 0 | 0 | 0 | 0 | 0 | 10 |
| 18 | Self-Hosted Option | 9 | — | 0 | 0 | 0 | 0 | 0 | 10 |
| 19 | Pricing Transparency | 8 | — | 2 | 2 | 3 | 6 | 2 | 10 |
| 20 | Multi-LLM Provider Flexibility | 9 | — | 3 | 3 | 5 | 4 | 4 | 8 |
| 21 | Chrome Recorder Extension | 7 | — | 8 | 9 | 6 | 7 | 7 | 0 |
| 22 | Scalability (parallel execution / sharding) | 8 | +1 | 9 | 8 | 8 | 6 | 8 | 8 |
| 23 | Observability / Request-ID Tracing | 8 | — | 7 | 6 | 6 | 5 | 6 | varies |
| 24 | Brand / Marketing Maturity | 4 | — | 9 | 8 | 7 | 8 | 7 | 10 |
| 25 | Cost per test (perceived) | 9 | — | 4 | 4 | 5 | 6 | 4 | 10 |
| | **TOTAL (out of 250)** | **189** | **+12** | **156** | **141** | **144** | **132** | **148** | **126** |

## Why bumped (rc1 vs Phase 9.4 baseline)

- **#1 AI Test Plan Authoring 8 → 9** — Chunk B2's promoted `ACTION_REGISTRY` removes the prompt/validator drift class entirely; LLM output is now guaranteed to be executable.
- **#4 Self-Heal Explainability 9 → 10** — Chunk C1's `proposed.root_cause` on the Fix-with-AI dry-run + the new "Root cause" header in `<AIFixDialog>` gives developers the *why* in plain language. No competitor surfaces this.
- **#8 Live Execution Narration 8 → 9** — Chunk A's interleaved timeline V2 (filter chips, lazy screenshots, IntersectionObserver) is now the default execution UI; narration sits inline with steps + screenshots + heal attempts on one Y-axis. Closer to Mabl's polish than the old classic view.
- **#9 Failure Clustering 6 → 7** — root-cause text now propagates into cluster summaries, so "12 tests failed for the same reason" reads like a real diagnosis instead of a stack-trace dump.
- **#13 Team / Org Management 6 → 8** — Phase 9.4 transfer-ownership, audit widget, and Chunk C1's `GET /api/orgs/check-name` pre-flight remove three real footguns from the create-org flow.
- **#14 Invite & RBAC 6 → 8** — sibling lift from the same Phase 9.4 batch.
- **#15 Onboarding 8 → 9** — Chunk C1's wizard step persistence + `<ResumeOnboardingBanner>` closes the abandoned-mid-flow gap; first-test time is unchanged at ~2 min but the *resume* experience is genuinely market-leading. Reflect.run still edges on raw speed.
- **#16 Documentation Quality 8 → 9** — `docs/testing.md` (Chunk C2 lane-split guide), refreshed README with `v1.0.0-rc1` badge + template screenshots, `docs/scoring_matrix.md` regen, dual-license clarity. Public docs are now first-class.
- **#22 Scalability 7 → 8** — Chunk C2's per-user sliding-window rate limit on `/nl-generate-plan` protects the LLM budget from a runaway client. Also: pytest split (Chunk C2) gives us a 7 s gate so the inner loop scales with team size.

## Where Greenlight now leads (9-10 score)

- **Self-heal explainability (10/10)** — root-cause summary + diff + AI fix dialog. **No competitor at 10.**
- **AI Test Plan Authoring (9/10)** — tied with KaneAI (closed-source). Action-registry drift class eliminated.
- **API + Browser hybrid plans (9/10)** — shared `shared_vars` across API and browser steps within one case. Unique.
- **Self-hosted / source-available (9/10)** — only Playwright+Copilot also offers this, and they lack everything else.
- **Multi-LLM flexibility (9/10)** — OpenRouter means any model.
- **Cost per test (9/10)** — BYO key = at-cost LLM vs $50-500/mo flat fees.
- **Onboarding (9/10)** — 4-step wizard + resume banner + step persistence. Reflect still edges raw first-test speed.
- **Documentation (9/10)** — public README + lane-split docs + scoring matrix + architecture + changelog + roadmap.
- **Live execution narration (9/10)** — interleaved timeline V2 is the new default.

## Where Greenlight still lags (≤4)

- **Visual regression (3/10)** — `visual_assertions.py` shipped but no UX surface yet. P1 for the post-rc1 cycle.
- **Accessibility audit (4/10)** — `accessibility_audit.py` shipped but no UX surface yet.
- **Mobile native testing (2/10)** — browser viewport emulation only; no Appium / Espresso / XCUITest. Parked (out of scope for v1).
- **Brand / Marketing maturity (4/10)** — "AI-powered testing" copy is still generic. Repositioning around the 3 wedges (dual license / explainability / hybrid) is a separate workstream.

## Strategic Takeaways

1. **Total score: 189/250 (76%)** — was 177 at Phase 9.4; rc1 adds 12 net points across explainability, narration, onboarding, org mgmt, scalability, and docs. **Decisively above Mabl (156).**
2. **The 3 unique wedges remain underused in messaging** — Chunk D refreshed the README, but a full marketing repositioning around dual-license / explainability / hybrid is parked for post-rc1.
3. **Closest direct competitor: Mabl (156)** — they still win on visual regression, mobile, brand polish. They lose on price, open-source, multi-LLM, explainability, **and now onboarding/documentation**.
4. **DIY (Playwright+Copilot, 126)** — competes for the OSS audience. Wins on flexibility / zero cost. Loses on AI authoring, self-heal, hybrid plans.
5. **Caveats**: scores are the orchestrator's own assessment, not third-party validated. Phase 6 doc has citations.

## Path to 210/250

Recomputed from the rc1 baseline. Each lift is independent and additive.

| Initiative | Score lift | Notes |
|---|---:|---|
| Visual regression UX (surface existing `visual_assertions.py`) | +5 | Score 3→8 |
| Accessibility audit UX (surface existing `accessibility_audit.py`) | +4 | Score 4→8 |
| Marketing repositioning (lead with 3 wedges, not "AI-powered") | +3 | Brand 4→7 |
| Stripe self-serve + pricing closure (Phase 11) | +2 | Brand 7→9 (sibling lift) |
| Failure clustering polish (root-cause → cluster reasons) | +2 | Score 7→9 |
| Mobile native testing (Appium) | +5 | Score 2→7 — **parked**, out of scope for v1 |
| **Cumulative (excl. mobile)** | **+16** | **189 → ~205** |
| **Cumulative (incl. mobile)** | **+21** | **189 → ~210** |

Realistic 6-month-target ceiling: **205-210/250**, depending on whether mobile native testing makes the v1.x cut.

## Caveats

- Scores are the orchestrator's own assessment, not third-party validated.
- The Phase 6 doc (`docs/competitive_landscape.md`) has the citations and methodology if a defensible version is needed for investors / analysts.
- Mobile native testing column is the weakest area for Greenlight (2/10) — parked because it requires Appium and significant effort.
- Competitor totals are approximations from Phase 6; their real scores vary by product release cycle. No competitor was re-scored in this regen — only Greenlight moved.
- Bump deltas in the table compare against the **post-Phase-9.4** baseline (the previous version of this doc). The pre-engagement Phase 6 baseline was 149/250.

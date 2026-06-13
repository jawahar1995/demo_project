# Gap synthesis — `analysis/` vs codebase vs personality

This document reconciles the first-pass `analysis/` folder with what actually
exists in `makerbay-qabot` as of **v1.0.0-rc2**, and flags items that should
**not** auto-enter the implementation queue.

---

## Source inventory (`analysis/`)

| Area | Files | Role |
|------|------:|------|
| `competitors/` | 4 | Mabl, Testim, Katalon, Applitools feature profiles |
| `features/` | 4 | NL conversion, autonomous gen, self-heal, visual AI specs |
| `testcases/` | 4 | Acceptance criteria per feature |
| `user-journeys/` | 14 | Detailed journey blueprints (some far future) |
| `next-gen-features/` | 4 | Intent healing, telemetry gen, predictive, copilot |
| Root | 2 | Gap analysis + prioritized task list (T-01–T-07) |

**Strength of original analysis:** Excellent *north-star* backlog and test IDs
for a broad QA platform.

**Weakness:** Treats several ROADMAP-**parked** capabilities as near-term
implementation (mobile, omnichannel, DevSecOps), and understates **UX surfacing**
of already-built backend modules.

---

## Feature-level truth table

| Feature / journey | `analysis/` claim | Code reality | Gap type |
|-------------------|-------------------|--------------|----------|
| Autonomous test generation | Checklist mostly open | `journey_crawler`, plan orchestrator, templates | **Polish** — not greenfield |
| NL → test conversion | TC-NL-* open | `NlPlanComposer`, `ACTION_REGISTRY`, rate limit | **Hardening** — conditional steps partial |
| Self-healing execution | Strong | `semantic_locator.py`, `runner/self_heal.py` | **Verify** — rc2 fixed imports; dataset path still broken |
| Visual AI regression | Checklist open | `visual_assertions.py` in runner | **UX gap**, not backend gap |
| Accessibility audit | In journey docs | `accessibility_audit.py` | **UX gap** |
| CI/CD predictive selection | Missing | Schedules + CI wizard; no git-diff mapper | **New build** (T-03) |
| Perf / Core Web Vitals | Missing (T-01) | `duration_ms` only | **New build** |
| Security scanner (T-02) | Missing | None | **New build** |
| Webhook catcher (T-04) | Missing | Outbound notify; inbound **501** | **New build** + fix 501s |
| Omnichannel (T-05) | Missing | None | **New build**, large |
| Synthetic data (T-06) | Partial | `datasets_service.py`, auto-signup creds | **Enhancement** |
| Mobile (T-07) | Missing | `mobile/` stub | **Out of v1 personality** |
| Collaborative PR review | Partial | `github_service` outbound | Dual-view UI not built |
| Executive release score | Missing | `pdf_report`, digest | **LLM feature** — later |

---

## Next-gen features (`analysis/next-gen-features/`)

| Doc | Ambition | Fit now? |
|-----|----------|----------|
| Behavioral intent healing | Rewrite flows on UI paradigm change | **Later** — overlaps self-heal; high risk |
| Conversational root-cause copilot | Chat over failures | Partially delivered via Fix-with-AI + root_cause |
| Telemetry-driven test generation | Prod traffic → tests | **Later** — needs telemetry ingestion product |
| Predictive selection + flakiness | T-03 overlap | **Wave 3** if CI time is the pain |

**Recommendation:** Do not start next-gen until Wave 0–1 complete — they
dilute the PH story.

---

## User-journey documents — tiering

### Tier A — Already aligned; maintain & test
- `onboarding-and-test-creation-details.txt`
- `failure-triage-and-self-healing-details.txt`
- `api-backend-testing-integration-details.txt`
- `cicd-integration-and-execution-details.txt` (minus predictive slice)
- `cross-environment-and-visual-validation-details.txt` (**UI** remains)

### Tier B — Post-launch differentiation (personality optional)
- `performance-budget-core-web-vitals-validation-details.txt` → T-01
- `automated-security-vulnerability-scanning-details.txt` → T-02
- `third-party-integration-webhook-validation-details.txt` → T-04
- `test-data-management-synthetic-generation-details.txt` → T-06
- `reporting-and-stakeholder-visibility-details.txt` (executive score)

### Tier C — Explicitly defer (conflicts with v1 ROADMAP)
- `mobile-native-app-testing-workflow-details.txt` → T-07
- `omnichannel-cross-platform-orchestration-details.txt` → T-05

### Tier D — Enterprise breadth (only if selling to Fortune 500)
- `collaborative-test-review-team-workflow-details.txt`
- Full inbound webhook + comment-back loop

---

## Corrections to `source-code-gap-analysis.txt`

| Original statement | Correction |
|--------------------|------------|
| "Mobile directory empty" | Still true — only `.env.example` |
| "Third-party webhooks — none" | **Partially wrong** — outbound webhooks + project notify exist; *inbound* 501 |
| "Comprehensive visual — strong" | **Backend strong, product weak** — scoring matrix 3/10 |
| "Scheduler gap" | **Fixed in rc2** |
| "Self-heal strong" | **Code paths repaired in rc2** — re-validate with integration test |

---

## What Analysis 2.0 adds over `analysis/`

1. **Personality filter** — stops T-05/T-07 from hijacking pre-PH sprint.
2. **rc2 delta** — separates fixed vs open audit findings.
3. **New P0** — `deepcopy` regression/incomplete fix not in original analysis.
4. **Auth gap on SSE/WS** — critical for self-host public URL story.
5. **Phased roadmap** tied to launch gates, not unbounded sprint 1–7 from T-01–T-07.

---

## Suggested mapping: old tasks → new waves

| Old ID | New wave | Notes |
|--------|----------|-------|
| — (audit/rc2) | **Wave 0** | deepcopy, SSE/WS auth, CORS, SSRF, storage RBAC |
| Surface visual/a11y | **Wave 1** | Not in T-01–T-07 but highest personality ROI |
| T-06 synthetic data | **Wave 2** | Smaller than T-01–T-05 |
| T-04 webhooks | **Wave 2–3** | Align with ROADMAP "Replace webhook 501s" |
| T-01, T-02, T-03 | **Wave 3** | Optional differentiation pack |
| T-05, T-07 | **Backlog / v2** | Out of personality for v1 |
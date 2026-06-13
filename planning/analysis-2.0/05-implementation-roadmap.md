# Implementation roadmap — for your confirmation

> **Status:** PROPOSED — no code has been written from this document yet.  
> Reply using [07-decision-checklist.md](07-decision-checklist.md).

Effort uses ROADMAP legend: **XS** <2h, **S** <1d, **M** 2–5d, **L** 1–3w, **XL** >3w.

---

## Wave 0 — Trust & security (pre-any public URL)

**Goal:** Close gaps that break core promises or leak execution data.  
**Gate:** Must complete before cloud deploy or Product Hunt.

| ID | Work item | Effort | Personality | Acceptance criteria |
|----|-----------|--------|-------------|---------------------|
| W0-1 | Fix `_apply_dataset`: `from copy import deepcopy` or `copy.deepcopy` | XS | Core | Dataset execution completes; unit test added |
| W0-2 | Add RBAC to `GET /executions/{id}/events` and `events-history` | S | Sovereign data | Non-member gets 403; member gets stream |
| W0-3 | Authenticate `ws/screenshots` + `ws/vnc` (cookie/JWT + project membership) | M | Sovereign data | Unauthenticated WS rejected |
| W0-4 | Server-side URL validation (block metadata IPs, localhost in prod) | M | Sovereign data | SSRF PoC fails in integration test |
| W0-5 | Production CORS: fail if `*` / open regex with credentials | S | Honest ops | Misconfig fails fast at startup |
| W0-6 | `encrypt_secret` fail-closed when `AUTH_ENCRYPTION_KEY` unset in prod | S | Sovereign data | No plaintext creds in prod mode |
| W0-7 | RBAC on `/storage/local/*`, `/discoveries/*`, `/admin/workers`, `/digest/global/test` | M | Team-ready | Cross-tenant read/write tests |
| W0-8 | Hide or remove dead Google/GitHub SSO buttons | XS | Honest | Login only shows working auth paths |
| W0-9 | Operator checklist: rotate `ADMIN_PASSWORD`, `SEED_DEMO_USERS=false`, JWT secret | S | Ops | SECURITY.md checklist signed off |

**Wave 0 estimated calendar:** ~1–2 weeks (single contributor).

---

## Wave 1 — Product personality finish (pre-Product Hunt)

**Goal:** Close the biggest *perceived* quality gaps vs Mabl without breadth creep.

| ID | Work item | Effort | Maps to | Acceptance criteria |
|----|-----------|--------|---------|---------------------|
| W1-1 | **Visual regression UI** — baseline capture, diff view, accept/reject on execution | L | scoring #10, Mabl parity | User approves baseline in UI; score path 3→7+ |
| W1-2 | **Accessibility audit UI** — run summary panel on execution/project | M | scoring #11 | a11y violations listed with WCAG refs |
| W1-3 | Graduate Bucket-A quarantined tests (auth/CSRF migration) | L | Engineering confidence | Quarantine −50+; CI integration lane green |
| W1-4 | Docker Compose dev stack (Mongo + API + UI + Playwright) | M | Onboarding | `docker compose up` → working local demo |
| W1-5 | Landing: competitor comparison + 3 wedges (not generic AI copy) | M | Brand 4→7 | Page cites dual-license, explainability, hybrid |
| W1-6 | `/pricing` + Stripe Checkout link (single tier) | M | ROADMAP Next | Self-serve commercial path exists |
| W1-7 | Dedicated demo stub app (optional but high PH impact) | M | ROADMAP Later | Wizard "Try demo" hits stub, not self-dogfood only |
| W1-8 | Real screenshot refresh in README/docs | S | GTM | Matches timeline V2 UI |

**Wave 1 estimated calendar:** ~3–5 weeks.

---

## Wave 2 — Launch mechanics (cloud + commercial)

**Goal:** Repeatable deploy and revenue path — **after** Wave 0–1.

| ID | Work item | Effort | Notes |
|----|-----------|--------|-------|
| W2-1 | Cloud deployment runbook (single-region: Mongo Atlas + VM/k8s + S3) | M | Document env, secrets, health checks |
| W2-2 | Inbound webhook handlers (replace 501s) — Jira/Linear/GitHub signature verify | L | ROADMAP Next; graduates xfailed tests |
| W2-3 | Per-org LLM usage tab (read-only) | M | `llm_usage` already recorded |
| W2-4 | Frontend bundle: lazy-load ProjectDetail deps | S–M | <250 KB gz initial target |
| W2-5 | Product Hunt asset pack (video, 3 screenshots, tagline, maker comment) | S | Marketing, not code |
| W2-6 | `test_runner.py` → `runner/` extraction completion | L | Maintainability |

---

## Wave 3 — Optional differentiation pack (from `analysis/` T-01–T-06)

**Only if you confirm "breadth" strategy** in checklist.

| ID | Old task | Effort | Tradeoff |
|----|----------|--------|----------|
| W3-1 | T-01 Core Web Vitals in runner | M | Engineering credibility; not PH-critical |
| W3-2 | T-03 Predictive test selection | L | CI time; needs git provider integration |
| W3-3 | T-04 Ephemeral webhook catcher | L | Backend dev delight |
| W3-4 | T-06 Schema-aware synthetic data | M | Extends datasets |
| W3-5 | T-02 DevSecOps scanner | M | New category; support burden |

**Explicitly excluded from default roadmap:** T-05 omnichannel, T-07 mobile (v2).

---

## Wave 4 — Post-launch growth

- Multi-LLM fallback (ROADMAP Later)
- Vite migration (CRA CVEs)
- Public benchmark page vs Mabl
- Helm chart self-host
- Next-gen intent healing / telemetry tests

---

## Dependency graph

```mermaid
flowchart TD
  W0[Wave 0 Trust/Security]
  W1[Wave 1 Personality Finish]
  W2[Wave 2 Launch Mechanics]
  W3[Wave 3 Optional Breadth]
  PH[Product Hunt]
  CLOUD[Cloud Deploy]

  W0 --> W1
  W0 --> CLOUD
  W1 --> PH
  W1 --> W2
  W2 --> CLOUD
  W1 --> W3
  W2 --> W3
```

---

## Recommended default (if you want one answer)

**Approve Wave 0 + Wave 1 entirely.**  
**Approve Wave 2 except W2-6 (runner extraction) unless maintainability is urgent.**  
**Defer Wave 3** until 30 days post-PH metrics.  
**Reject Wave 3 mobile/omnichannel** for 2026 unless enterprise deal requires it.

---

## Test mapping (from `analysis/testcases/`)

When implementing, attach acceptance tests:

| Wave item | Primary testcase file |
|-----------|----------------------|
| W1-1 | `analysis/testcases/visual-ai-regression-testcases.txt` |
| W1-2 | `analysis/user-journeys/accessibility-compliance-automated-auditing-details.txt` |
| W0-* | `docs/external_audits` + new integration tests |
| W3-1 | `analysis/user-journeys/performance-budget-*` |
| W3-3 | `analysis/user-journeys/third-party-integration-webhook-*` |

---

## What I will implement after you confirm

1. You fill [07-decision-checklist.md](07-decision-checklist.md) (or reply inline).
2. I execute approved waves in order, PR-sized chunks, matching repo conventions.
3. After each wave, run unit + integration lanes and report quarantine delta.
4. No Product Hunt / cloud work until you explicitly green-light Wave 2 items.
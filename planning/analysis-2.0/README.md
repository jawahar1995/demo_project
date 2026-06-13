# Greenlight — Analysis 2.0

> **Purpose:** Independent second-pass evaluation of `analysis/`, the live
> codebase, and existing product docs — scoped to **product personality** and
> your next implementation round **before** Product Hunt, marketing, and
> cloud deployment.
>
> **Created:** 2026-06-04  
> **Inputs reviewed:** all 32 files under `analysis/`, `README.md`, `ROADMAP.md`,
> `docs/competitive_landscape.md`, `docs/scoring_matrix.md`,
> `docs/external_audits/*`, `CHANGELOG.md` (through `1.0.0-rc2`), targeted
> code verification.
>
> **Not in scope yet:** code changes, commits, or deployment — this folder is
> the decision package for your confirmation.

---

## How to use this folder

| # | Document | Read when |
|---|----------|-----------|
| 1 | [01-product-personality.md](01-product-personality.md) | You want the non-negotiable identity lens for every priority call |
| 2 | [02-competitive-position.md](02-competitive-position.md) | You want where Mabl/Testim/KaneAI/etc. sit vs Greenlight today |
| 3 | [03-quality-assessment.md](03-quality-assessment.md) | You want an honest rc-stage quality scorecard (product + engineering) |
| 4 | [04-gap-synthesis.md](04-gap-synthesis.md) | You want what `analysis/` got right/wrong vs the repo |
| 5 | [05-implementation-roadmap.md](05-implementation-roadmap.md) | **Start here for approvals** — phased work items with effort & deps |
| 6 | [06-pre-launch-gates.md](06-pre-launch-gates.md) | Security, legal, ops checklist before public URL / PH / cloud |
| 7 | [07-decision-checklist.md](07-decision-checklist.md) | Checkbox list to reply to so implementation can begin |

---

## Executive summary (30 seconds)

**Greenlight today (v1.0.0-rc2)** is a strong **authoring + explainability +
self-host** product (scoring matrix ~**189/250**, ahead of Mabl ~156) with
weak **visual regression UX**, **mobile native**, and **go-to-market polish**.
The original `analysis/` folder optimizes for a *broader enterprise QA
platform* (perf budgets, DevSecOps, omnichannel, mobile) — several items
**conflict with ROADMAP "Won't do" / parked scope** and should not lead v1
unless you explicitly expand personality.

**Recommended sequence:**

1. **Wave 0** — Trust & security (fix latent runtime bug, close SSE/WS auth
   gaps, production config gates).
2. **Wave 1** — Personality-aligned product finish (surface `visual_assertions`
   + `accessibility_audit` in UI, graduate quarantined tests, Docker Compose,
   pricing/landing wedges).
3. **Wave 2** — Launch mechanics (cloud deploy runbook, PH assets, commercial
   Stripe tier) — **after** Wave 0–1 sign-off.
4. **Wave 3+** — Optional differentiation from `analysis/` (Core Web Vitals,
   webhook catcher, predictive CI) — only if you want to chase Mabl on
   *breadth* instead of doubling down on *open + explainable + hybrid*.

Confirm via [07-decision-checklist.md](07-decision-checklist.md).
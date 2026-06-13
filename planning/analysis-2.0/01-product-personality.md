# Product personality — Greenlight

This is the **filter** for everything in Analysis 2.0. Items that grow the
product in directions contradicting this list are marked **out-of-personality**
unless you explicitly override in the decision checklist.

---

## Core identity (what you are)

| Pillar | Meaning | Proof in repo |
|--------|---------|---------------|
| **Real browser truth** | Tests run on Playwright Chromium, not simulated DOM | `test_runner.py`, `runner/dispatcher.py` |
| **AI authors, humans edit** | NL → structured plan JSON; registry-validated steps | `ACTION_REGISTRY`, `NlPlanComposer`, Chunk B2 |
| **Explainable healing** | Failures show *why*, not just *what* broke | `proposed.root_cause`, timeline V2, `<AIFixDialog>` |
| **Hybrid API + UI** | One case, shared vars across HTTP and browser steps | `api_step_runner.py`, plan schema |
| **Sovereign data** | Self-host, Polyform NC, BYO LLM key — artifacts stay in user's Mongo/S3 | README, `SECURITY.md`, dual license |
| **Team-ready, not enterprise-bloated** | Orgs, RBAC, invites — without quote-only sales gate | Phase 9.x org stack |

**Elevator line (recommended):**  
*"Self-hosted AI QA that runs real Chromium, explains why tests broke, and keeps your screenshots on your infra."*

---

## Emotional tone (how it should *feel*)

- **Fast first value** — onboarding wizard, templates, resume banner (~2 min to first run).
- **Transparent** — public roadmap, changelog, scoring matrix; pricing should be visible (ROADMAP Next).
- **Honest** — defer or label 501 routes; don't show SSO buttons that 404.
- **Developer-respectful** — request IDs, lane-split tests, source-available; not a black-box recorder-only tool.

---

## Anti-personality (ROADMAP "Won't do" + practical limits)

| Pattern | Why it fights personality |
|---------|---------------------------|
| Per-test / per-seat SaaS metering | Conflicts with per-deployment commercial license |
| DOM simulation runner | Invalidates visual + hybrid value prop |
| Closed-source-only distribution | Polyform NC is non-negotiable |
| Separate hand-written DSL | Plan stays JSON; LLM authors data |
| **Mobile native (Appium) in v1** | ROADMAP parks this; `mobile/` is empty except `.env.example` |
| Selling or exfiltrating run artifacts | User-owned storage only |

---

## How `analysis/` maps to personality

| `analysis/` theme | Personality fit |
|-------------------|-----------------|
| NL conversion, autonomous generation, self-healing | **High** — core story |
| Visual AI regression | **High** — backend exists; UX is the gap |
| User journeys: onboarding, CI/CD, failure triage | **High** — largely implemented |
| Performance budgets, DevSecOps scanner, omnichannel | **Medium** — compelling but *breadth* play; risks diluting v1 |
| Mobile Maestro/Appium wrapper | **Low for v1** — explicitly parked |
| Next-gen: behavioral intent healing, telemetry generation | **Later** — aligns long-term, not pre-PH |

---

## Messaging wedges (use these, not "AI-powered testing")

1. **Dual license** — evaluate free (NC), pay for production/commercial.
2. **Explainable self-heal** — only player at 10/10 on matrix criterion #4.
3. **API+browser hybrid in one plan** — criterion #5 at 9/10.

Competitors win on **visual ML baselines (Mabl)**, **locator strength UI (Testim)**,
and **device grid scale (KaneAI)** — don't claim parity there until shipped.
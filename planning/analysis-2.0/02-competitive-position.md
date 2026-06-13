# Competitive position — where the market is vs Greenlight

> Synthesizes `analysis/competitors/*`, `docs/competitive_landscape.md`, and
> `docs/scoring_matrix.md`, re-validated against **rc2** codebase state.

---

## Positioning grid

```
                    Enterprise / suite breadth
                              ▲
                              │
         Mabl ●               │        ● Functionize
         Testim ●             │
                              │
    ──────────────────────────┼──────────────────────────► AI-native authoring
                              │
         KaneAI ●             │     ● Greenlight (target: explainable +
                              │       self-host + hybrid)
         Reflect ●            │
                              │
                              ▼
                    Indie / fast self-serve
```

**Greenlight's chosen quadrant:** AI-native authoring + **self-serve +
self-host** (not enterprise quote-only). You compete with Mabl on *story*
but win on *distribution model* and *transparency*.

---

## Competitor snapshot (from `analysis/competitors/`)

| Vendor | Their strength | Their weakness (your opening) | Greenlight today |
|--------|----------------|------------------------------|------------------|
| **Mabl** | Auto-heal, visual ML, execution timeline | Hidden pricing, demo-only eval, black-box | Timeline V2 is competitive; visual UX lags (3/10) |
| **Testim** | Smart locators, locator strength meter, groups | Tricentis lock-in, mobile is separate SKU | Semantic locator strong; no inline strength meter UI |
| **Katalon** | (in analysis set via gap doc) Full platform breadth | Heavy, sequential CI mindset | Parallel runner + rate limit; no predictive selection |
| **Applitools** | Visual AI / Eyes | Narrow (visual-only), not full E2E author | `visual_assertions.py` partial; no Eyes-class UX |
| **KaneAI** | English → test + cloud grid + code export | Per-agent $199–299/mo on top of grid | NL authoring tied; no multi-browser grid product |
| **Playwright + Copilot** | Free, infinite flexibility | No plan authoring, heal, org, notifications | You lead on productization of OSS stack |

---

## Scorecard (directional, not audited)

From `docs/scoring_matrix.md` (rc1 baseline; rc2 is bugfix-only):

| | Total /250 | vs Greenlight |
|---|-----------:|---------------|
| **Greenlight** | **189** | — |
| Mabl | 156 | You lead by 33 |
| Functionize | 148 | +41 |
| KaneAI | 144 | +45 |
| Testim | 141 | +48 |
| Reflect | 132 | +57 |
| Playwright+Copilot | 126 | +63 (different buyer) |

**Where you lead (9–10):** explainability, NL authoring, hybrid plans,
self-host, multi-LLM, cost-per-test, onboarding/docs, live narration.

**Where you lag (≤4):** visual regression UX (3), a11y UX (4), mobile (2),
brand/marketing (4).

**Path to ~205/250 without mobile:** surface visual + a11y UI (+9),
marketing repositioning (+3), Stripe/pricing (+2), cluster polish (+2) —
matches ROADMAP/scoring doc.

---

## `analysis/` competitive tasks vs reality

| Task (from `implementation-task-with-description-by-priority.txt`) | Beats whom? | Personality fit | Recommendation |
|---------------------------------------------------------------------|-------------|-----------------|----------------|
| T-01 Core Web Vitals | Mabl partial (perf in runs) | Medium | **Wave 3** — after launch |
| T-02 DevSecOps scanner | Snyk/OWASP overlap | Low–medium | **Defer** — not in README promise |
| T-03 Predictive test selection | Katalon CI time | Medium | **Wave 3** — needs git integration depth |
| T-04 Webhook catcher | ngrok/Stripe sandboxes | High for backend devs | **Wave 3** — inbound webhooks 501 today |
| T-05 Omnichannel OTP | Nobody well | Low for v1 | **Defer** |
| T-06 Synthetic data | Testim data tools | Medium | **Wave 2** — extends existing `datasets_service` |
| T-07 Mobile wrapper | Mabl/Testim mobile | **Out of v1** | **Won't do** per ROADMAP |

---

## What competitors will say about you (prepare answers)

| Attack | Honest response |
|--------|-----------------|
| "You're not enterprise SOC2/SAML-complete" | SAML path exists; document what's configured vs roadmap |
| "Visual testing is weak" | Acknowledge; backend shipped, UI is next wave |
| "No mobile farm" | Browser emulation + extension recorder; native mobile parked |
| "AI is just GPT wrapper" | ACTION_REGISTRY + semantic locator + real Playwright — show timeline |

---

## Competitive priority for *your* next round

**Do not** try to match Mabl feature-for-feature before launch.

**Do** cement three proofs in demo + landing:

1. Side-by-side timeline + root-cause fix flow (beat Mabl on explainability).
2. One hybrid API+browser case in onboarding demo.
3. Self-host + license story (beat everyone on trust).

Then close the **visual regression UX** gap — it's the #1 score drag and the
most cited Mabl advantage in `analysis/competitors/mabl-product-features.txt`.
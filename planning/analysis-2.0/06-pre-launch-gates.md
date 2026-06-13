# Pre-launch gates — security, legal, ops, marketing

Use this **after** Wave 0–1 implementation (or in parallel for ops-only items).
Nothing here replaces `SECURITY.md` — it indexes what matters for *your* launch
sequence.

---

## Gate A — Security (blocking public internet)

| # | Requirement | Owner | Reference |
|---|-------------|-------|-----------|
| A1 | Rotate `ADMIN_PASSWORD`; never use documented dev default | Operator | `SECURITY.md`, ROADMAP P0 |
| A2 | `SEED_DEMO_USERS=false` in production | Operator | Chunk B1 |
| A3 | Strong `JWT_SECRET` + `AUTH_ENCRYPTION_KEY` | Operator | `.env.example` |
| A4 | Wave 0 auth on SSE, WS, storage, discoveries | Engineering | `05-implementation-roadmap.md` W0-2–W0-7 |
| A5 | CORS locked to real frontend origin(s) | Operator | Audit P2 #15 |
| A6 | SSRF URL policy on project create/update | Engineering | W0-4 |
| A7 | Registration rate limit + consider email verify | Engineering | Audit P1 #12 |
| A8 | Dependency audit: `pip-audit` + document starlette/FastAPI bump plan | Engineering | ROADMAP Later |
| A9 | No execution screenshots/traces on public preview without auth | Engineering | W0-3 |

**Exit criteria:** External security review or internal red-team cannot read
another user's execution via ID guessing.

---

## Gate B — Legal & commercial

| # | Requirement | Notes |
|---|-------------|-------|
| B1 | Polyform NC visible on landing + repo | Already in README |
| B2 | Commercial license page links to `LICENSE-COMMERCIAL.md` | Email → Stripe when W1-6 ships |
| B3 | `security@` and `licensing@` addresses live (not placeholders) | ROADMAP Chunk B1 |
| B4 | Privacy policy + data processing story for self-host | **Gap** — add before EU users |
| B5 | Terms for hosted cloud (if you operate SaaS) | Required only if *you* host customer data |

**Exit criteria:** A company lawyer or founder can answer "where does my data live?"
in one sentence.

---

## Gate C — Operational (cloud deploy)

| # | Requirement | Notes |
|---|-------------|-------|
| C1 | Mongo backups + retention policy | Hot executions unbounded today |
| C2 | S3 or local artifact storage sized + lifecycle | Screenshots grow fast |
| C3 | Playwright/browser deps on runner image | Chromium bootstrap documented |
| C4 | Health check that reflects real readiness | Fix misleading startup comment |
| C5 | OpenRouter key rotation procedure | SECURITY.md checklist |
| C6 | Worker queue monitoring / stuck execution alerts | Already partially built |
| C7 | `docker compose` or Helm for reproducible deploy | W1-4 or W2-1 |

**Exit criteria:** Restore-from-backup drill completed once.

---

## Gate D — Product & marketing (Product Hunt)

| # | Requirement | Notes |
|---|-------------|-------|
| D1 | 60–90s demo video: URL → plan → run → timeline → root cause | `scripts/record_product_tour.py` |
| D2 | Three wedges above the fold on landing | Personality doc |
| D3 | Honest limitations footnote (visual beta, no native mobile) | Builds trust |
| D4 | Self-host quick-start <15 min | Docker Compose W1-4 |
| D5 | PH hunter schedule + first comment draft | Community, not ads |
| D6 | Support channel (Discord/GitHub Discussions/issues) | Response SLA stated |
| D7 | Post-PH spike: rate limits verified under load | Chunk C2 |

**Exit criteria:** Five strangers complete onboarding without founder help.

---

## Gate E — Engineering quality bar

| # | Requirement | Target |
|---|-------------|--------|
| E1 | Integration pytest lane required on release tag | Green |
| E2 | Quarantined tests | <100 or documented burn-down plan |
| E3 | No P0 NameErrors in runner paths | Including datasets + heal |
| E4 | CHANGELOG + version tag `v1.0.0` (not rc) | When gates A–D pass |

---

## Launch sequence recommendation

```
Wave 0 complete → Gate A partial
Wave 1 complete → Gates D + E
Private beta (10–20 users) → Gate A full + C
Stripe/pricing live → Gate B
Cloud deploy to production URL → Gate C
Product Hunt → Gate D (all)
v1.0.0 tag → Gate E
```

**Do not run Product Hunt on rc2 with open SSE/WS** — that is a reputational
risk, not just a security ticket.
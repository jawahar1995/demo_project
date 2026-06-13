# Greenlight Product Hunt Launch — Competitive Analysis, Gap Assessment & Go-to-Market Sequence

## 1. Rescored Competitive Analysis (250-Point Framework)

| Dimension | Max | Greenlight | Mabl | Testim | KaneAI | Octomind | QA.tech | Rainforest |
|-----------|-----|-----------|------|--------|--------|----------|---------|------------|
| **AI Capabilities** | 50 | **44** | 32 | 28 | 38 | 30 | 24 | 18 |
| **Platform Features** | 50 | **42** | 46 | 40 | 30 | 35 | 28 | 38 |
| **Enterprise Readiness** | 50 | **22** | 44 | 38 | 18 | 20 | 14 | 42 |
| **Developer Experience** | 50 | **38** | 36 | 34 | 40 | 42 | 32 | 28 |
| **Business Factors** | 50 | **42** | 40 | 28 | 24 | 22 | 18 | 34 |
| **TOTAL** | **250** | **188** | 198 | 168 | 150 | 149 | 116 | 160 |

**Greenlight ranks 2nd** with 188/250, 10 points behind Mabl (198). This is an honest, conservative re-score based on verified shipped features as of v1.53.

### Category-by-Category Analysis

#### AI Capabilities (Greenlight: 44/50 — Leader)
| Criterion | Score | Why |
|-----------|-------|-----|
| Test generation from URL | 10/10 | Multi-pass 5-phase observable orchestrator. Best-in-class — Mabl and KaneAI are single-pass black-box. |
| Self-healing | 9/10 | Three-tier: semantic (no LLM) → AI selector → full AI regen. Mabl only does AI selector; Octomind does full regen but no semantic tier. |
| NL→test generation | 6/10 | `nl_case_generator.py` exists but UI not yet wired. KaneAI leads here (9/10). |
| AI narration | 8/10 | Per-case LLM narration with stock fallbacks. Unique — no competitor does this. |
| Failure analysis | 5/10 | `FailureClusters.jsx` groups by pattern but no root-cause AI. Testim and Applitools lead (8/10). |
| Capture/data linkage suggestions | 6/10 | `capture_suggestor.py` — dual-layer heuristic + AI. Partially unique. |

#### Platform Features (Greenlight: 42/50 — Strong)
| Criterion | Score | Why |
|-----------|-------|-----|
| Browser/engine coverage | 8/10 | Chromium + Firefox + WebKit. Mabl offers +Safari mobile. No native iOS/Android. |
| API testing | 8/10 | Unified browser + API in one plan, auto-discovered from crawl. Unique. Mabl has separate API product. |
| Cross-browser matrix | 7/10 | Multi-engine fan-out per execution. Mabl has better matrix reporting. |
| Device emulation | 7/10 | Viewport/mobile/touch presets. Mabl has real device cloud. |
| CI/CD integration | 8/10 | GitHub Actions/GitLab CI/Jenkins snippet builders + webhook. Good but no managed CI app. |
| Execution controls | 9/10 | Pause/resume/force-abort, live browser view, VNC. Better than most. |
| Reporting/export | 8/10 | PDF + CSV + XLSX + Markdown. Mabl has better dashboards. |
| Test recording | 7/10 | Chrome extension recorder. Functional but Testim's is more polished. |

#### Enterprise Readiness (Greenlight: 22/50 — Critical Gap)
| Criterion | Score | Why |
|-----------|-------|-----|
| SSO/SAML | 5/10 | JWT + OAuth (Google, GitHub) implemented. No SAML/OIDC enterprise flow. |
| RBAC | 7/10 | Owner/Admin/Editor/Viewer at org level. Mabl has custom roles. |
| Audit trail | 5/10 | Execution audit exists. No comprehensive activity log. |
| SOC2/GDPR compliance | 0/10 | **Not certified. Mabl and Rainforest are.** Dealbreaker for enterprise. |
| Managed cloud option | 0/10 | **No managed offering. Self-host only.** Testim, Mabl, Rainforest are SaaS. |
| SLAs | 0/10 | Not applicable — self-hosted. |
| Rate limiting | 0/10 | **None implemented.** Critical vulnerability. |
| Security headers | 3/10 | Basic CORS + CSRF. No CSP/HSTS/X-Frame. |
| API versioning | 2/10 | No versioned endpoints. Breaking changes affect all clients. |

#### Developer Experience (Greenlight: 38/50 — Strong)
| Criterion | Score | Why |
|-----------|-------|-----|
| Documentation | 4/10 | **No user docs portal. README is 2 lines. No API reference.** Octomind leads (9/10). |
| Onboarding | 6/10 | URL-based generation is fast. Project templates exist. No interactive tutorial. |
| Inspector/editor | 8/10 | Step-level editor with semantic selectors, drag-and-drop plan canvas, dependency graph. |
| Trace/debug viewer | 8/10 | In-app Playwright trace viewer with JWT-secured tokens. Live browser streaming. |
| Extensibility | 6/10 | Chrome extension, webhooks, documented extension points. No plugin marketplace. |
| CLI experience | 6/10 | API-first, curl recipes, CI/CD snippet builders. No dedicated CLI binary. |

#### Business Factors (Greenlight: 42/50 — Differentiator)
| Criterion | Score | Why |
|-----------|-------|-----|
| Open source | 10/10 | **Only AI-native QA tool that's open source.** Self-hostable. No licensing fees. |
| Pricing | 10/10 | Free during beta. User pays only LLM tokens (~$0.001/run). Mabl: $500–2000/mo. |
| Vendor independence | 10/10 | Bring your own OpenRouter key. No lock-in. Run on your infra. |
| Community | 3/10 | No LICENSE, CONTRIBUTING.md, GitHub stars, Discord. Early stage. |
| Case studies | 2/10 | **None.** Competitors have public case studies with metrics. |
| Market awareness | 2/10 | Pre-Product Hunt. Zero distribution. |
| Responsiveness | 5/10 | Self-hosted means instant fixes. No vendor ticket queue. But no 24/7 support. |

---

## 2. Bugs & Technical Issues to Fix Before Launch

### P0 — Would Cause Failures at Launch Scale

| # | Issue | File(s) | Fix |
|---|-------|---------|-----|
| 1 | **No rate limiting** | `server.py`, all routes | Add `slowapi` or FastAPI middleware — per-IP 60/min, per-token 200/min |
| 2 | **No CI/CD pipeline** | `.github/workflows/` | Add `ci.yml` — lint + backend tests + frontend build |
| 3 | **No Docker support** | Root | Add `Dockerfile`, `docker-compose.yml` (frontend + backend + mongo + playwright) |
| 4 | **Zero frontend tests** | `frontend/src/__tests__/` (empty) | Write tests for Login, Dashboard, ProjectDetail, ExecutionDetail |
| 5 | **Hardcoded secrets risk** | `backend/.env` | Verify `.env` is `.gitignore`d; rotate any committed secrets |
| 6 | **LLM retry can hang UI** | `backend/llm_service.py` | Add timeout ceiling (30s total across all retries) + UI "generating..." timeout indicator |
| 7 | **No connection pooling config** | `server.py` MongoDB init | Set `maxPoolSize=50`, `minPoolSize=5` on `AsyncIOMotorClient` |
| 8 | **README.md is empty (2 lines)** | Root `README.md` | Write proper README: badges, quick-start, architecture diagram, links |

### P1 — Would Degrade Experience

| # | Issue | Fix |
|---|-------|-----|
| 9 | Security headers missing | Add CSP, HSTS, X-Frame-Options, X-Content-Type middleware |
| 10 | No database indexes | Create indexes on `executions.project_id`, `case_runs.execution_id`, `llm_usage.session_id` |
| 11 | Error boundaries not on all pages | Wire `ErrorBoundary` to Dashboard, Projects, Settings |
| 12 | No pagination | Add cursor-based pagination to list endpoints returning >100 docs |
| 13 | VNC hardcodes 127.0.0.1 | Make VNC host configurable via env var |
| 14 | Frontend fetching uses raw useEffect | Adopt React Query for Dashboard + Projects (caching, dedup) |
| 15 | No skeleton loading states | Add skeleton cards for Dashboard, ProjectDetail, ExecutionDetail |
| 16 | Dark mode partially wired | Verify all pages; fix any light-only components |

### P2 — Launch Polish

| # | Issue | Fix |
|---|-------|-----|
| 17 | Zod not wired to Login forms | Wire `loginSchema`/`registerSchema` into form submission |
| 18 | `_migrate_plans_on_startup` is a stub | Either implement or remove |
| 19 | No automated backup | Add `mongodump` cron job or S3 export script |
| 20 | Swagger UI inline HTML in `server.py` | Extract to template file |
| 21 | No pre-commit hooks | Add Husky (frontend lint) + pre-commit (Python black/isort) |

---

## 3. Missing Use Cases & Target Audience Workflows

### Critical Workflow Gaps

| # | Workflow | Why It Matters | Recommendation |
|---|----------|---------------|----------------|
| 1 | **"Push to PR → auto-run tests → block merge on failure"** | Standard CI expectation. Without this, teams won't adopt. | Implement GitHub PR status check integration — POST check run with conclusion. Already have webhook + PR comments; need status check API. |
| 2 | **Scheduled recurring runs** | Teams expect nightly regression. `scheduler.py` has cron support but no UI to configure it. | Add "Schedule" tab to project settings — cron picker, enabled toggle, next-run display. |
| 3 | **Team invites / org management** | Product Hunt signups = teams, not individuals. No multi-user org management visible. | Add "Members" tab — invite by email, role assignment, pending/accepted states. |
| 4 | **Monorepo / multi-service testing** | Modern SaaS has 3–10 services. Greenlight is single-project-per-URL. | Allow multiple URLs per project (microservice mode) or project groups with cross-service dependencies. |
| 5 | **Visual regression testing** | Flaky visual diffs are the #1 gap vs. Applitools/Percy. `assert_visual_diff` exists but is heuristic (no pixel baselines). | Implement real screenshot diffing with baseline management. |
| 6 | **Mobile app testing** | No Android/iOS support. Competitors (Mabl, Testim) have device farms. | Phase 2 — Playwright Android/WebKit mobile. Not launch-blocking. |
| 7 | **PDF/email testing** | SaaS products generate PDFs, send emails. No testing support. | Low priority for launch; note in roadmap. |
| 8 | **Accessibility testing** | Growing regulatory requirement (WCAG). Semantic locators use a11y tree — could expose axe-core integration. | Post-launch: axe-core step type `assert_a11y`. |

### Target Audience Expectation Checklist

What a mid-market engineering manager expects on first visit:

- [ ] **"Try it in 2 minutes"** — interactive demo with a public test site (todo app, e-commerce demo). Currently: user must create project, add URL, wait for generation. Add a pre-loaded demo project.
- [ ] **Clear pricing page** — not just FAQ. "Free during beta" needs a pricing page with planned tiers.
- [ ] **Comparison page** — "Greenlight vs. Mabl / Testim / Selenium" — the competitive analysis should be a public page.
- [ ] **Documentation portal** — Docusaurus/GitBook with Getting Started, API Reference, CI/CD Guides.
- [ ] **SOC2/GDPR status page** — even if not certified, state the posture clearly.
- [ ] **Case studies** — even 2 lightweight ones (internal dogfooding, beta user) with metrics.
- [ ] **GitHub stars / OSS community** — public repo with LICENSE, CONTRIBUTING.md, issues, discussions.
- [ ] **Status page** — status.greenlight.dev showing uptime, incident history.

---

## 4. Deployment & Marketing Sequence Essay

### Phase 1: Foundation (Weeks 1–2) — "Launch-ready stability"

The primary objective is hardening — Product Hunt traffic will expose every reliability gap. No feature work happens here.

**Infrastructure:**
1. **Dockerize everything.** Write `Dockerfile` for backend, `Dockerfile` for frontend build+serve, and `docker-compose.yml` that spins up: MongoDB 7, backend (FastAPI + uvicorn), frontend (nginx serving static build), and a Playwright browser container. This is the deployment target for launch day. Add health checks to all services.
2. **CI/CD pipeline.** `.github/workflows/ci.yml` — on every push to `main`: lint Python (ruff), run 303 backend tests, lint frontend (eslint), build frontend, verify Docker builds. Nothing merges without passing.
3. **Rate limiting.** `slowapi` middleware on FastAPI — 60 requests/minute per IP for all `/api/` routes, 10/min for `/api/projects/{id}/execute` (test execution starts), 200/min for authenticated users with token.
4. **MongoDB connection pool.** Set `maxPoolSize=50` on Motor client. Add connection timeout (5s), server selection timeout (5s). Log pool stats at startup.
5. **Security headers.** FastAPI middleware that adds: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Strict-Transport-Security: max-age=31536000`, `Content-Security-Policy: default-src 'self'`.
6. **Seed a demo project.** On first startup, auto-create a "Greenlight Demo" project pointing at a simple public todo app. Pre-generate the test plan. New users see it immediately on dashboard.

**Product:**
7. **Frontend test suite.** Write Jest + Testing Library tests for critical paths: login flow (valid/invalid), dashboard renders executions, project detail loads plan, execution detail shows timeline. 20–30 tests minimum.
8. **Error boundary coverage.** Verify `ErrorBoundary` wraps Dashboard, Projects, ProjectDetail, ExecutionDetail, Settings. Any unhandled exception shows a "Something went wrong" card with retry — never a white screen.
9. **LLM timeout ceiling.** In `llm_service.py`, add a total elapsed timeout of 30 seconds across all retries. If exceeded, return a graceful error that the frontend can display as "AI generation taking longer than expected — please try again."
10. **Rotate all secrets.** Verify `.env` is `.gitignore`d. Rotate MongoDB password, JWT secret, OpenRouter key, admin password. Any credential that may have been in git history must be invalidated.

**Documentation:**
11. **README.md rewrite.** Professional README: project title + tagline, badges (build passing, version, license), 1-paragraph pitch, 2-minute quick-start (docker compose up), architecture diagram (ASCII or mermaid), feature highlights table, "Why Greenlight?" comparison snippet, links to docs/community.
12. **LICENSE file.** Choose AGPL-3.0 (protects the codebase while allowing self-hosting — standard for OSS dev tools).
13. **CONTRIBUTING.md.** How to set up dev environment, run tests, submit PRs, code style guide.

### Phase 2: Product Polish (Weeks 3–4) — "First impression excellence"

The 30 seconds after a visitor lands will determine whether they stay or bounce. This phase is about the experience.

**UX:**
14. **React Query migration (Dashboard + Projects).** Cache API responses, deduplicate parallel requests, show stale data while refetching. The current `useEffect` pattern causes loading spinners on every navigation. With React Query, navigating between pages feels instant.
15. **Skeleton loading states.** Replace spinner-only loading with skeleton cards for: Dashboard execution list, Projects grid, Project detail tabs, Execution timeline. This is a massive perceived-performance win.
16. **Dark mode verification pass.** Ensure all 13 pages, 45 components, and every modal respect `dark:` variants. Fix any light-mode-only elements.
17. **Zod form validation.** Wire `loginSchema` into Login page error states. Wire `projectSchema` into project creation. Show field-level errors, not generic toasts.
18. **Onboarding wizard.** After creating first project, show a 3-step guided overlay: Step 1 "Generate your first test plan" (button triggers generation), Step 2 "Run it" (button triggers execution), Step 3 "See the results" (links to execution detail). Dismissible, skippable, shown once.
19. **Interactive demo.** A `/demo` page that loads a pre-configured demo project. No signup required. Visitor clicks "Run Demo Tests" → watches a real execution happen with live screenshots. CTA to sign up at the end. This is the #1 conversion tool for Product Hunt.

**Content & SEO:**
20. **Pricing page.** `/pricing` — Free tier (during beta, all features), Pro tier (planned: $49/mo/seat, advanced analytics + priority support), Enterprise tier (planned: custom, SSO + SAML + SLA). "Grandfathered pricing for beta users" banner.
21. **Comparison pages.** `/compare/mabl`, `/compare/testim`, `/compare/selenium` — structured comparison tables from the competitive analysis, with screenshots and migration guides.
22. **Documentation portal.** Set up a Docusaurus site at `docs.greenlight.dev`. Pages: Getting Started (5-minute quickstart), Core Concepts (plans, modules, groups, cases), CI/CD Setup (GitHub Actions, GitLab CI, Jenkins), API Reference (from OpenAPI schema), Self-Hosting Guide, FAQ.
23. **Landing page improvements.** Add social proof section (even if it's "Built by engineers who ran QA at [companies]"), add a comparison table snippet, add "Trusted by" logos if any beta users exist, add GitHub star count widget.

### Phase 3: Community & Distribution (Week 5) — "Product Hunt launch prep"

**Community:**
24. **Open the GitHub repo.** Make it public (if not already). Add issue templates (bug report, feature request). Add GitHub Discussions. Pin the README and CONTRIBUTING.
25. **Set up Discord server.** Welcome channel, #general, #help, #showcase, #contributing. Discord invite link in README, footer, and docs.
26. **Launch blog post.** Write a 2000-word launch post: "Why we built an open-source AI test platform." Covers: the problem (QA is expensive and brittle), our approach (AI generation + self-healing + open source), technical architecture deep-dive, comparison to Mabl/Testim, open-source philosophy, roadmap. Publish on dev.to, Hacker News, and the blog section of docs.
27. **Product Hunt listing preparation.** Write the tagline (max 60 chars), description (max 260 chars), first comment (founder story + ask), prepare 5 screenshots (dashboard, test generation, live execution, self-heal diff, CI/CD pipeline), prepare a 90-second demo video, recruit 5–10 beta users to leave early reviews.

**Pre-launch checklist:**
28. **Load test.** Run `artillery` or `k6` against the deployment — simulate 500 concurrent users hitting `/api/projects`, `/api/executions`. Ensure p99 latency < 2s, zero 5xx errors.
29. **Monitoring.** Set up UptimeRobot or BetterStack on `greenlight.dev` and `api.greenlight.dev`. Alert on downtime.
30. **Backup strategy.** Automated `mongodump` to S3 every 6 hours. Documented restore procedure.

### Phase 4: Launch Day (Week 6)

- 6:00 AM PST: Product Hunt listing goes live
- 8:00 AM: Launch blog post published on dev.to + HN
- 9:00 AM: Tweet thread from founder account
- 10:00 AM: Discord welcome blast to all new members
- Throughout day: Monitor server load, respond to every Product Hunt comment within 15 minutes, triage GitHub issues
- Evening: Post-mortem — what broke, what surprised us, what to fix tomorrow

### Phase 5: Post-Launch (Weeks 7–12) — "Climb to #1"

The 188→198 gap to Mabl is closeable within 6 weeks:

| Week | Action | Score Impact |
|------|--------|-------------|
| 7 | NL→case generation UI wired | AI: +3 (6→9) |
| 7 | Visual regression with pixel baselines | Platform: +3 (42→45) |
| 8 | GitHub PR status checks | Enterprise: +3 (22→25) |
| 8 | Scheduled recurring runs UI | Platform: +2 (42→44) |
| 9 | Docusaurus docs + API reference | DX: +4 (38→42) |
| 9 | Team invites / org management | Enterprise: +3 (22→25) |
| 10 | 3 customer case studies published | Business: +5 (42→47) |
| 10 | SOC2 readiness documentation | Enterprise: +3 (22→25) |
| 11 | Managed cloud beta (first 50 teams) | Enterprise: +5 (22→27) |
| 11 | Community growth (500+ GitHub stars, 200+ Discord) | Business: +3 (42→45) |
| 12 | axe-core accessibility step type | Platform: +1 (42→43) |

**Projected score after 6 weeks:** Greenlight 218 → would overtake Mabl (198) and become the #1 AI-native QA tool.

---

## 5. Files to Create/Modify

### New Files (Phase 1–2)
| File | Purpose |
|------|---------|
| `Dockerfile.backend` | Backend container build |
| `Dockerfile.frontend` | Frontend nginx build |
| `docker-compose.yml` | Full stack orchestration |
| `.github/workflows/ci.yml` | CI pipeline |
| `LICENSE` | AGPL-3.0 |
| `CONTRIBUTING.md` | Contribution guide |
| `frontend/src/pages/Pricing.jsx` | Pricing page |
| `frontend/src/pages/Demo.jsx` | Interactive demo |
| `frontend/src/components/OnboardingWizard.jsx` | Guided first-run flow |
| `frontend/src/lib/reactQuery.ts` | React Query client + hooks |
| `backend/middleware/rate_limit.py` | Rate limiting middleware |
| `backend/middleware/security_headers.py` | Security headers middleware |

### Modified Files
| File | Change |
|------|--------|
| `README.md` | Complete rewrite |
| `frontend/src/pages/Landing.jsx` | Add social proof, comparison snippet, star count |
| `frontend/src/pages/Login.jsx` | Wire Zod validation |
| `frontend/src/pages/Dashboard.jsx` | React Query + skeleton states |
| `frontend/src/pages/Projects.jsx` | React Query + skeleton states |
| `frontend/src/pages/ProjectDetail.jsx` | Onboarding wizard trigger on first project |
| `frontend/src/App.jsx` | Add `/demo`, `/pricing`, `/compare/:competitor` routes |
| `backend/server.py` | Rate limit + security headers middleware, pool config |
| `backend/llm_service.py` | 30s total timeout ceiling |
| `frontend/src/lib/faqs.js` | Add pricing FAQ entries |

---

## Verification

1. `docker-compose up` → frontend on :3000, backend on :8000, all services healthy
2. `npm test` in `frontend/` → 30+ tests passing with no failures
3. `pytest backend/tests/` → 303+ tests passing
4. GitHub Actions CI → green check on push to main
5. Rate limit: `for i in {1..100}; do curl /api/projects; done` → some return 429
6. Demo page: visit `/demo` → see pre-loaded project, click "Run" → live execution in 10 seconds
7. Product Hunt launch checklist: all 30 items verified

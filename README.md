# Greenlight

> AI-authored, self-healing end-to-end QA testing — point it at any URL, get a real Playwright test plan that runs, retries, and reports.

[![License: Polyform NC](https://img.shields.io/badge/license-Polyform_NC_1.0-blue.svg)](LICENSE)
[![Commercial license available](https://img.shields.io/badge/commercial-available-green.svg)](LICENSE-COMMERCIAL.md)
[![Version](https://img.shields.io/badge/version-1.9.18-green.svg)](CHANGELOG.md)
[![Backend: FastAPI](https://img.shields.io/badge/backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![Frontend: React 19](https://img.shields.io/badge/frontend-React_19-61dafb.svg)](https://react.dev/)
[![Runner: Playwright](https://img.shields.io/badge/runner-Playwright-2EAD33.svg)](https://playwright.dev/)

## What is Greenlight?

Greenlight is an open, self-hostable QA platform that turns a URL into a
running Playwright test plan in about ten minutes. An LLM crawls the
app, proposes structured modules / groups / cases (including API
contract tests), executes them against real Chromium, and self-heals
selectors when the DOM drifts. You see live narration, screenshots,
and failure clusters as the run progresses; alerts go to Slack /
Discord / Teams / email, and issues can be filed straight into Jira or
Linear.

## Why Greenlight?

- **Versus hand-written Playwright**: skip the first 80% — the AI
  writes the plan, you edit. Self-healing keeps it green when the UI
  ships changes.
- **Versus Mabl / Testim / Reflect**: self-hostable, source-available,
  no per-test pricing. Your test data and screenshots never leave your
  infrastructure.
- **Versus KaneAI / Functionize**: real Chromium (not DOM simulation),
  full API+browser hybrid steps, plus a Chrome MV3 recorder you can
  ship in front of any test author.

## Features

- 🤖 AI test-plan generation from a URL — natural-language → validated step plan
- 🔀 **Change-driven testing** — push a commit / open a PR and Greenlight reads the diff, writes targeted cases, runs them on the branch-matched environment, and reports back ([docs/commit-testing.md](docs/commit-testing.md))
- 💬 **Teams chat agent** — ask for status/reports, propose runs, or `test pr 42` from Microsoft Teams; propose-then-approve, fully audited ([docs/teams-agent.md](docs/teams-agent.md))
- 🖱️ **Take control mid-run** — your mouse/keyboard drive the live Chromium page for captchas, OTPs, manual checks; any OS, no VNC
- 🎭 Real Playwright Chromium execution (no DOM simulation)
- ✨ Self-healing selectors + AI fix-with-failure loop with **root-cause summary**, **vision-grounded** by failure screenshots ([docs/vision-ai.md](docs/vision-ai.md))
- 🔌 API + browser hybrid testing (JSON Schema assertions, perf baselines)
- 🔐 Auth-aware crawling (form login, bearer, SAML SSO)
- ⚡ Multi-engine parallel execution with autoscaling worker pool, warm browser sandboxes, and PRO queue priority ([docs/scaling.md](docs/scaling.md))
- 🌐 Multi-environment + **multi-role credentials** (run as admin/user/…) and a test-data library with in-app grid editing ([docs/environments-and-roles.md](docs/environments-and-roles.md))
- 📺 **Mabl-parity vertical timeline** — single Y-axis with steps + screenshots + narration + heal-attempts on one scroll, in-app DOM time-travel
- 🧰 **Project templates** — `tpl_auth`, `tpl_ecom_checkout`, `tpl_saas_settings`, `tpl_form_validation`, `tpl_search_filter` — first-test in one click
- 👥 Org / team management — multi-tenant with RBAC, invite flows, transfer-ownership, audit widget
- 🚀 4-step onboarding wizard — first test in under 2 minutes, **resumes on the saved step** if you close the tab
- 🚦 **Per-user rate-limited LLM access** (10 calls/min default; admin bypass) — protects the OpenRouter budget from a runaway client
- 📦 CI/CD wizard (GitHub Actions, GitLab CI, CircleCI, Azure)
- 📢 Slack / Discord / Teams / webhook + Jira / Linear (outbound)
- 🎥 Chrome MV3 recorder extension
- 📑 Dual licensing — Polyform NC for source-available use, commercial license for proprietary deployments
- 🧪 **Bundled demo stub** — static `/demo-stub` app + `/demo` hub so first tests never aim at your production URL

## Status

Pre-1.0. Production-shaped (multi-tenant, RBAC, observability,
dual-licensed) but the public-launch checklist in
[SECURITY.md](SECURITY.md#pre-deployment-checklist) MUST be walked
through before exposing a deployment to the open internet.

## Screenshots

Captured with Playwright against a running deployment (`yarn start` on `:3000`,
API on `:8001`). Timeline V2 is the default execution view; classic Gantt is
`?classic=1`.

```bash
cd backend && python capture_readme_screens.py
# optional:
#   SCREENSHOT_BASE_URL=http://localhost:3000
#   SCREENSHOT_PROJECT_ID=proj_…   # project with at least one execution
```

Requires `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `backend/.env` and Playwright
Chromium (`python -m playwright install chromium`).

| Landing | Login | Dashboard |
|---|---|---|
| ![Landing](docs/screenshots/01-landing.png) | ![Login](docs/screenshots/02-login.png) | ![Dashboard](docs/screenshots/03-dashboard.png) |

| Timeline V2 (default) | Classic (`?classic=1`) |
|---|---|
| ![Timeline V2](docs/screenshots/04-execution-timeline-v2.png) | ![Classic](docs/screenshots/05-execution-classic.png) |

| Demo stub login | Demo hub (`/demo`) |
|---|---|
| ![Demo stub](docs/screenshots/06-demo-stub-login.png) | ![Demo hub](docs/screenshots/07-demo-hub.png) |

After sign-in, the stub dashboard is saved as
`docs/screenshots/06b-demo-stub-app.png`.

**Try the demo:** open `/demo` in the app → wizard with `?demo=1` pre-fills
`/demo-stub/login.html` and credentials `demo` / `demo-secret`.

Legacy JPEG aliases (timeline/classic):  
[phase10_polished_timeline.jpeg](docs/phase10_polished_timeline.jpeg) ·
[phase10_classic_with_banner.jpeg](docs/phase10_classic_with_banner.jpeg)

## Architecture

```mermaid
flowchart LR
  user([User])
  ext[Chrome Extension<br/>MV3 recorder]
  ui[React 19 UI<br/>shadcn/ui + Tailwind]
  api[FastAPI server.py<br/>routes/ + runner/]
  llm[OpenRouter LLM]
  mongo[(MongoDB)]
  s3[(S3 / local<br/>artifacts)]
  pw[Playwright<br/>Chromium]
  user --> ui
  user --> ext
  ext --> api
  ui <-- SSE --> api
  api <--> mongo
  api <--> llm
  api --> pw
  pw --> s3
```

See [docs/architecture.md](docs/architecture.md) for the full subsystem
breakdown.

## Quick start (local dev, ~10 min)

```bash
git clone https://github.com/aatrala/makerbay-qabot.git greenlight
cd greenlight

# 1) env
cp backend/.env.example backend/.env       # fill OPENROUTER_API_KEY, JWT_SECRET, etc.
cp frontend/.env.example frontend/.env
# For local dev convenience, set SEED_DEMO_USERS=true in backend/.env so
# the admin+greenlight@… / testuser+greenlight@… demo accounts come up
# on first boot. Keep it FALSE (or unset) in production — see SECURITY.md.

# 2) backend deps + chromium
cd backend
pip install -r requirements.txt
playwright install chromium

# 3) frontend deps
cd ../frontend
yarn install

# 4) run
# (in one terminal)
cd backend && uvicorn server:app --reload --port 8001
# (in another)
cd frontend && yarn start
```

The CRA dev server proxies `/api` and `/ws` to the backend so session
cookies work on `localhost:3000` (no cross-port cookie issues).

Visit <http://localhost:3000>, sign in with the admin you seeded in
`backend/.env` (or the demo `admin+greenlight@makerbay.xyz` when
`SEED_DEMO_USERS=true`), paste a URL, and click **Generate Plan**.

### Docker Compose (Mongo + API + UI)

```bash
cp .env.docker.example .env.docker
# Edit .env.docker — set JWT_SECRET, AUTH_ENCRYPTION_KEY, ADMIN_PASSWORD
docker compose --env-file .env.docker up --build
```

Open [http://localhost:3000](http://localhost:3000) (API on port **8001**). Chromium
for test runs is installed inside the `backend` image via Playwright.

### One-shot Mongo for dev

```bash
docker run -d --name greenlight-mongo -p 27017:27017 mongo:7
# then set MONGO_URL=mongodb://localhost:27017 in backend/.env
```

## Tech stack

- **Backend**: Python 3.11, FastAPI 0.110, Motor (async MongoDB),
  Playwright 1.58, bcrypt, PyJWT, Pydantic 2
- **Frontend**: React 19, CRA via craco, Tailwind 3.4, shadcn/ui
  (Radix), React Router 7, axios, sonner, recharts
- **LLM**: OpenRouter (single provider, configurable model)
- **Optional**: Resend (email digests), AWS S3 (artifact store),
  python-saml + xmlsec (SAML SSO)
- **Recorder**: Chrome MV3 extension (`/extension`)

## Configuration

All runtime config lives in two env files (templates committed):

- [`backend/.env.example`](backend/.env.example) — mandatory keys:
  | Var | Purpose |
  |---|---|
  | `MONGO_URL` | Mongo connection string |
  | `DB_NAME` | Database name |
  | `JWT_SECRET` | HS256 signing secret (`secrets.token_urlsafe(48)`) |
  | `AUTH_ENCRYPTION_KEY` | Fernet key for encrypted project creds |
  | `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Seeded admin on first boot |
  | `OPENROUTER_API_KEY` | LLM provider key |
  | `CORS_ORIGINS` | Allowed frontends |
- [`frontend/.env.example`](frontend/.env.example) — just `REACT_APP_BACKEND_URL`
  (and optional `REACT_APP_GA4_ID`).

The backend `.env.example` documents every optional var (Resend, AWS
S3, SAML, headless mode) inline.

## Development

```bash
# Backend — fast UNIT lane (~7s, default; no Mongo / no HTTP / no LLM)
cd backend && pytest                       # or: make test-unit
# Backend — full INTEGRATION lane (~12 min; Mongo + HTTP + LLM-mocked)
make test-integration

# Frontend tests
cd frontend && CI=true yarn test --watchAll=false

# Frontend lint (via CRA / craco)
cd frontend && yarn build   # lint runs as part of build

# Production frontend build
cd frontend && yarn build
```

See [docs/testing.md](docs/testing.md) for the lane split.

## Project structure

```
/app
├── backend/                 FastAPI app, Playwright runner, integrations
│   ├── server.py            entrypoint + custom Swagger
│   ├── routes/              APIRouters (auth, projects, executions, plans…)
│   ├── runner/              parallel worker queue, dispatcher, step executor
│   ├── integrations/        outbound issue trackers (Jira / Linear)
│   ├── migrations/          versioned Mongo migrations
│   └── tests/               pytest suite + tests/live + tests/integration/legacy
├── frontend/                React 19 + CRA (craco) primary UI
│   └── src/pages /components /lib /hooks /__tests__
├── extension/               Chrome MV3 recorder (manifest, popup, content, bg)
├── docs/                    architecture.md + screenshots
├── memory/                  PRD, runbooks, archived planning docs
├── scripts/                 record_product_tour.py (Playwright tour video)
├── test_reports/            historical pytest junit XMLs
├── CHANGELOG.md             Keep a Changelog 1.1.0 format
├── ROADMAP.md               Now / Next / Later / Won't do
└── README.md                you are here
```

## Documentation

- [Architecture overview](docs/architecture.md)
- [Competitive landscape](docs/competitive_landscape.md)
- [Competitive scoring matrix](docs/scoring_matrix.md)
- [Roadmap](ROADMAP.md)
- [Changelog](CHANGELOG.md)
- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Commercial licensing](LICENSE-COMMERCIAL.md)

## License

Dual-licensed:

- **Non-commercial use** (eval, research, personal projects, internal
  pre-prod): free under [Polyform Noncommercial 1.0.0](LICENSE).
- **Commercial use** (production, hosted services, integration into
  paid products): see [LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). By submitting a contribution
you agree your work is dual-licensed under the same terms.

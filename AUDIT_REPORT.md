# Greenlight — Recursive Improvement Audit (2026-06-12)

Scope: marketing site, application UI, backend, tests, refactor safety.
Every finding below was verified against the code at commit `a3ddc59` (v1.3.4).

---

## a) UI/UX changes with 10x leverage

### Marketing site

| # | Finding | Where | Why it matters |
|---|---------|-------|----------------|
| A1 | **Hero pill and hero glow blobs have no `dark:` variants** — `bg-emerald-50 border-emerald-200 text-emerald-700` renders as a glaring light chip on a dark page; the `bg-emerald-100/70` / `bg-blue-100/60` blobs wash out dark mode | `Landing.jsx:73-74, 80-81` | First impression for every dark-mode visitor (developer audience = mostly dark mode) |
| A2 | **No interactive demo on the landing page itself.** `/demo` exists but the hero CTA sends users to register first. Embed a read-only live execution (or replayed run) directly in the hero carousel slot | `Landing.jsx` Hero / `Demo.jsx` | "Show, don't tell" is the single highest-converting change for a dev-tool landing page |
| A3 | **Pricing fallback silently shows a hardcoded price** (`A$399 / seat / project / month`) when the config fetch fails — risk of showing a wrong price | `Pricing.jsx:14-18, 116` | Pricing errors destroy trust; show a loading/error state instead of a stale default |
| A4 | **Pricing has one PRO tier + waitlist only.** No free-tier card, no FAQ on the page, no annual toggle | `Pricing.jsx` | The README promises "free, no credit card" but the pricing page doesn't show a free tier card — message mismatch |

### Application

| # | Finding | Where | Why it matters |
|---|---------|-------|----------------|
| A5 | **No root React error boundary.** `ErrorBoundary.jsx` exists (and has a test!) but is mounted nowhere; only `QueryErrorBoundary` wraps 3 data sections. Any render error = white screen — exactly the v1.3.4 Settings bug. Mount it once around `<App/>` in `index.js` | `index.js`, `App.js`, `components/ErrorBoundary.jsx` | Converts every future white-screen into a recoverable "something broke + reload" card. Single biggest resilience win, ~5 lines |
| A6 | **ExecutionDetail dual-view debt**: classic Gantt (`?classic=1`) and Timeline V2 both live, with a deprecation banner. Two code paths to maintain, users see a mode toggle they shouldn't need | `ExecutionDetail.jsx:132-141, 394-403` | Delete classic, keep V2 — less clutter, matches your own ROADMAP item (b) |
| A7 | **ProjectDetail = 5 tabs, ExecutionDetail = ~1,900 lines of stacked banners** (zombie banner, browser-missing banner, auth-failure banner, failing-step hero, GitHub info…). Triage the banner stack into one prioritized "what's wrong + one action" slot | `ProjectDetail.jsx:585-597`, `ExecutionDetail.jsx:698-1015` | Failure triage is the product's core moment; one clear next action beats 4 stacked banners |
| A8 | **Onboarding wizard is good (4 steps) but nothing pulls a stalled user back** beyond `ResumeOnboardingBanner`. Add a "time-to-first-green-run" checklist on Dashboard (3 items, dismissible) | `OnboardingWizard.jsx`, `Dashboard.jsx` | Activation ("first test < 5 min") is your own stated north star |
| A9 | **Command palette exists (Ctrl+K) but is not discoverable** — surface a hint chip in the top bar; the empty-state copy should mention it | `CommandPalette.jsx`, `AppLayout.jsx` | You already paid for the feature; discoverability is free leverage |
| A10 | **WS stream/auth tokens passed as query params** (`?token=…`) end up in proxy/access logs. Short-lived + scoped, so acceptable, but prefer subprotocol header or first-message auth when convenient | `LiveBrowserViewer.jsx:66`, `useExecutionStream.js` | Hygiene; low effort during the next touch of that code |

---

## b) Critical bugs

Ordered by severity.

| # | Bug | Where | Detail |
|---|-----|-------|--------|
| B1 | **P0 unresolved: shipped default `ADMIN_PASSWORD`** still flagged 🔴 in ROADMAP. Any reachable preview is one curl from takeover | `ROADMAP.md` P0 #1, `SECURITY.md` | Operator action, but it's been red for a while — automate: refuse to boot in `GL_ENV=production` with the known default |
| B2 | **No security-response headers anywhere.** Backend middlewares = request-id, JWT guard, canonical-host, CORS only. No `Content-Security-Policy`, `X-Frame-Options`/`frame-ancestors`, `X-Content-Type-Options`, `HSTS` — and the frontend HTML/host config sets none either | `server.py:554-744` | Clickjacking + XSS blast-radius. One small middleware fixes all four |
| B3 | **White-screen class of bug still open** (see A5). v1.3.4 fixed one instance (Settings); without a root boundary the next unguarded `undefined.x` in any page reproduces it | `index.js` | 5-line fix, kills a recurring bug class |
| B4 | **Leaked WebSocket on unmount during reconnect window.** `connect()` never checks `cancelled` at entry and the `setTimeout(connect, 2000/3000)` reconnect timers are never cleared — unmounting while a retry is pending opens a new WS that nothing closes (server holds a phantom screenshot-stream consumer) | `LiveBrowserViewer.jsx:55-94` | Store/clear the timer id and early-return in `connect()` if `cancelled` |
| B5 | **`lazyRetry` reload guard never resets.** `sessionStorage["gl-chunk-reload"]` is set on the first chunk-failure reload but never cleared on success — the *next* deploy during the same tab session throws to the user instead of auto-reloading | `App.js:19-28` | Clear the key after a successful app mount |
| B6 | **103 quarantined backend tests** (`_quarantine_map.json`) — each is a documented, parked failure (test-order pollution, stale fixtures, bucket A/G residue). They are latent bugs and dead coverage | `backend/tests/_quarantine_map.json`, `docs/test_triage.md` | Your ROADMAP already tracks graduation; the count hasn't moved much — schedule it as real work |
| B7 | **`except Exception: pass` swallows errors in ~8 prod paths** (auth index creation, api tokens, artifact store, agent bot/chat). Most are deliberate best-effort, but none log — failures become invisible | `auth.py:407`, `api_tokens_module.py:52,73,82`, `artifacts/store.py:138`, `agent_*.py` | Add `logger.debug/warning` to each; 30-minute pass |

Not bugs (verified healthy): no bare `except:`, zero `console.log` in prod frontend code, no deprecated `datetime.utcnow`, SSRF guard (`url_validation.py`) covers private/link-local/metadata, Mongo-backed sliding-window rate limiting is atomic, CORS locks to explicit origins in production, interval cleanup counts match.

---

## c) What to test for 10x consistency

Current state: backend has a strong unit/integration lane split (good), but the frontend has **13 test files for 162 source files**, **no coverage threshold in CI**, and there is **no E2E suite for Greenlight's own UI** — notable for a product that sells E2E testing.

Priority order:

1. **Dogfood: run Greenlight on Greenlight.** Point a Greenlight project at your own staging URL, run the generated plan in CI on every PR. This is simultaneously your best regression suite and your best marketing asset ("we ship every release through Greenlight").
2. **Smoke E2E for the 5 money paths** (Playwright, ~10 tests): register → onboarding wizard → first plan generated; run execution → see live timeline; failing run → failing-step hero → AI fix dialog; billing checkout redirect; org invite accept. You already have `data-testid` everywhere — the suite is cheap to write.
3. **Root-boundary regression test**: render each lazily-loaded page with a throwing child and assert the boundary catches (prevents the white-screen class forever).
4. **Coverage gate in CI**: add `coverageThreshold` to `frontend/package.json` (start at current %, ratchet up). CI already runs `--coverage` — the numbers are currently advisory only.
5. **Quarantine burn-down as a tracked metric**: fail CI if `_quarantine_map.json` grows; report the count in the CI summary. (You have `make test-quarantined-bucket` — wire bucket A into a weekly scheduled job.)
6. **Contract tests for the SSE/WS streams** (`useExecutionStream`, `/ws/screenshots`, `/ws/control`): reconnect, token expiry mid-stream, and unmount-during-retry (catches B4-class bugs).
7. **Visual regression on marketing + the timeline** — you already generate light/dark screenshots in `test_reports/ui-audit`; assert against baselines instead of eyeballing.
8. **a11y assertions**: add `jest-axe` to the component tests (you sell an accessibility-audit feature; your own UI should pass one).

---

## d) Can you refactor without breaking? Yes — with the lanes below

The codebase is in better shape than most (runner/ extraction half-done, no unused components, clean lint). Safe targets, in order of risk:

**Zero-risk (delete/move only)**
- `mobile/` is empty (0 bytes) — delete.
- `backend/capture_screens.py`, `generate_favicon.py` — imported by nothing; move to `scripts/` or delete.
- `terminals/` (256K), `test_result.md` (32K), stale `planning/` artifacts — archive out of the repo root.
- `CHANGELOG.md` is 128K — split older releases into `docs/changelog/`.

**Low-risk (mechanical, test-backed)**
- Finish the `test_runner.py` → `runner/` extraction (W2-6, already on your roadmap). `test_runner.py` is down to 868 lines and mostly re-exports; finish and delete legacy import paths (`runner/artifacts.py` noqa F401 shims).
- Rename `test_iter1..50_features.py` (50 files) to behavior-based names. Pure rename, quarantine map keys must be updated in the same commit.
- Add logging to the silent `except Exception: pass` sites (B7).

**Medium-risk (do behind the existing test suites)**
- Remove the classic execution view: delete `ExecutionTimeline.jsx` (354 lines), `ClassicViewDeprecationBanner.jsx`, and the `?classic=1` branch in `ExecutionDetail.jsx`. Banner already announces deprecation; V2 has tests.
- Split `ExecutionDetail.jsx` (1,898 lines, 16 useState) into `ExecutionHeader`, `FailureBanners`, `ExecutionBody` — extract-component only, no behavior change.
- Split `CustomerService.jsx` (1,084 lines, 7 page components in one file) into one file per page; `App.js` already imports them by name so only the import path changes.

**Guardrails for all of it**
- One refactor lane per PR; `make test && make test-integration` before/after; frontend `yarn build` must stay green (it's your lint).
- Don't touch `journey_crawler.py` (3,342 lines) or `plan_orchestrator.py` opportunistically — they're the product's core and need characterization tests first.

---

## Suggested sequence (highest leverage first)

1. B3/A5 — mount root ErrorBoundary (5 lines).
2. B2 — security headers middleware (~20 lines).
3. B1 — refuse-to-boot on default admin password in production (~10 lines).
4. B5, B4 — the two small frontend lifecycle bugs.
5. A1 — dark-mode fixes on Landing hero.
6. c-1/c-2 — dogfood run + 10 smoke E2Es in CI.
7. A6 + classic-view removal (UX win + refactor win in one).
8. Quarantine burn-down cadence (B6/c-5).

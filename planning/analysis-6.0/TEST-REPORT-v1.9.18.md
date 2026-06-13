# TEST REPORT v1.9.18

Date: 2026-06-13
Role: Senior Test Lead
Test target: `https://greenlightyourapp.com`
Account used: supplied sample account `aatrala+m1@gmail.com`
Build observed: UI surfaces show `v1.9.17`; repo target report version is `v1.9.18`.

## Executive Summary

Greenlight is broadly usable across public marketing pages, login, dashboard, project list, project detail, billing, support, and execution report views. The supplied sample account can sign in successfully, project data is present, the failed execution report is readable, and mobile pages do not create page-level horizontal overflow.

The largest open risks are still around conversion/demo depth, WebSocket auth hygiene, test hardening, and a few product UX defects found in the live pass. The most important functional issue found during this pass is a project-detail loading/data race: the project initially reports `LOADING...`, `0 modules`, `0 test cases`, and disables `Run all tests` even though the selected plan shows 3 cases. The state corrects after switching to the Executions tab.

## Requested Item Status

| Item | Current status | Evidence | Recommendation |
| --- | --- | --- | --- |
| A2: Landing-page interactive demo | Open | Landing hero has rotating preview shots and a CTA to `/demo`, but no embedded read-only execution replay in the hero. | Build a real replay/demo widget directly in the hero with timeline, screenshots, pass/fail narration, and no auth requirement. |
| A10 / c6: WebSocket auth hygiene + contract tests | Partially open | `LiveBrowserViewer.jsx` still opens `/ws/screenshots/:id?token=...` and `/ws/control/:id?token=...`. `useExecutionStream.js` also documents `?token=` for SSE. Reconnect timer cleanup is fixed in `LiveBrowserViewer`, and backend stream-auth tests exist, but frontend contract tests for reconnect/token expiry/unmount were not found. | Move WS auth to first-message or subprotocol auth. Add explicit frontend tests for reconnect, token mint failure, token expiry, unmount cleanup, and finished-run no-reconnect behavior. |
| B7: Silent exception logging | Partially complete | Core paths now include several `logger.warning/debug/exception(..., exc_info=True)` calls, but broad `except Exception` paths remain in auth, API tokens, artifact store, agent chat/bot, server, and routes. `auth.revoke_jwt` still ends with `except Exception: pass`. | Continue targeted burn-down in auth/API/artifact/agent paths before touching runner/crawler files. Require a log line or explicit documented noop for every broad catch. |
| B6 / c5: Quarantine burn-down | Open | `backend/tests/_quarantine_map.json` count is still 103. Split observed: `bucketG=58`, `bucketA=40`, `openrouter=4`, `network=1`. CI guard exists and baseline is 103. | Start graduation with bucketA and bucketG. Lower `_quarantine_baseline.txt` whenever count shrinks. |
| c4 / c8: Frontend coverage and a11y gates | Open | CI runs `yarn test --coverage --watchAll=false`, but no `coverageThreshold` or `jest-axe` dependency/assertions were found. Frontend has 22 test files, including page/component coverage, but no a11y gate. | Add realistic coverage thresholds first, then add `jest-axe` smoke assertions for Login, Landing, Projects, ProjectDetail, ExecutionDetail, Settings, and Billing. |

## Visual / Functional Test Coverage

Covered:

- Public desktop: landing, demo, login, register mode, forgot password, changelog.
- Public mobile: landing, demo, login, protected-route redirect.
- Auth desktop: login, dashboard, projects, project detail, executions tab, execution report, settings, billing, support.
- Auth mobile: login redirect, projects page, mobile navigation drawer.
- Code/status checks: WebSocket auth path, quarantine count, frontend CI coverage config, broad exception logging patterns.

Not covered:

- Starting a new paid/prod-impacting execution. Existing sample-account execution data was used.
- Full automated regression suite. This was a visual/manual exploratory pass with targeted repo inspection.
- Local app UI in the in-app browser. Local CRA/static targets were blocked by the browser client with `ERR_BLOCKED_BY_CLIENT`; production was used for the UI pass.

## Open Issues

| ID | Severity | Area | Observation | Expected |
| --- | --- | --- | --- | --- |
| BUG-1918-01 | High | Project detail | On first load of `proj_82d021edf8a9`, the project header showed `LOADING...`, metrics showed `Modules 0` and `Test cases 0`, and `Run all tests` was disabled while the plan selector showed `Login and Invoice Creation Flow (3)`. Switching to the Executions tab corrected the metrics to 2 modules / 3 cases and enabled Run all tests. | Project detail should hydrate into one consistent state without requiring a tab switch. |
| BUG-1918-02 | Medium | Execution report screenshots | Existing execution `exec_6b0154f25040` loaded the hero failure screenshot, but six inline timeline step screenshots reported `naturalWidth=0`, indicating broken thumbnails/images. | Timeline screenshots should load or show a clear unavailable state for each step. |
| BUG-1918-03 | Medium | Dashboard chart | Console repeatedly logs Recharts warning: chart width/height are `-1`. The dashboard still renders, but this suggests a fragile responsive container. | Trend chart should initialize with stable non-negative dimensions and no repeated console warnings. |
| BUG-1918-04 | Medium | Generated demo test plan / runner quality | Existing demo-stub execution failed all 3 cases because the generated semantic target looked for `Username`, while the demo login form uses a different accessible label. | Bundled demo flow should produce a green first run or self-heal the semantic target reliably. |
| BUG-1918-05 | Medium | Landing conversion | Landing CTA sends users to registration or a separate demo page, but the hero does not embed the requested read-only execution replay. | First viewport should show a real replay/demo without requiring navigation or auth. |
| BUG-1918-06 | Low | Login UX | Successful login displayed `Welcome back` but remained on `Please wait...` for several seconds before navigation. It did eventually reach the app. | Login should transition quickly or show a clearer progress state if post-login bootstrap is slow. |
| BUG-1918-07 | Low | Mobile app header | Authenticated mobile header compresses organization label into `Personal - aaowner`, losing spacing between org and role. | Header should either hide role text or preserve spacing/readability on mobile. |
| BUG-1918-08 | Low | Public mobile landing | Wide code and comparison-table content is internally wider than the viewport. Page-level overflow is contained, but the content relies on clipped/internal horizontal handling. | Wide content should have explicit mobile affordances, such as clear horizontal scroll containers or stacked comparison rows. |
| BUG-1918-09 | Low | Local developer workflow | `yarn start` reported CRA compiled successfully at `localhost:3001`, but neither curl nor the in-app browser could connect to that port during this pass. Static serving also required a workaround. | Local dev server should remain reachable after reporting success, or the failure should be visible in logs. |

## Positive Findings

- Login with the supplied account succeeds.
- Public landing, demo, auth, and changelog pages render at desktop and mobile widths.
- Mobile pages tested did not create page-level horizontal scroll.
- Mobile authenticated navigation drawer opens and presents the expected destinations.
- Project list shows the sample account projects and supports open/delete controls.
- Billing page renders after allowing enough time for async loading.
- Execution report has useful failure summary, first-failure hero, timeline filters, DOM time-travel buttons, and downloadable report affordance.

## Release Risk Assessment

Release confidence: Moderate.

The app is usable for core exploration, but the project-detail race, broken timeline screenshots, demo-run failure, and remaining backlog items keep this from a clean release-candidate pass. For conversion and first-run trust, A2 and BUG-1918-04 are the most visible gaps. For engineering confidence, A10/c6, B6/c5, B7, and c4/c8 remain the highest-value hardening items.

## Recommended Next Actions

1. Fix project-detail data hydration so metrics, status label, and Run button are consistent on first load.
2. Repair timeline screenshot URLs/fallback rendering for existing execution artifacts.
3. Make the bundled demo execution path green, then embed a replay of that run in the landing hero.
4. Replace WS query-token auth with first-message or subprotocol auth and add frontend contract tests.
5. Add `jest-axe` and a realistic frontend coverage threshold in CI.
6. Start quarantine burn-down by graduating bucketA/bucketG entries and lowering the 103 baseline as the count drops.

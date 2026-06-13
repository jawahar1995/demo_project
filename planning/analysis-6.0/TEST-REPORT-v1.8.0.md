# TEST REPORT v1.8.0

Date: 2026-06-12
Role: Senior Tester
Scope: frontend and backend flows for project creation, onboarding, test plan creation, discovery, test execution, live browser view, execution report, timeline, screenshots, and global settings.

## Executive Summary

The application had several usability and runtime defects around execution observability and system configuration. The most visible issues were the live browser panel looking stuck while execution was running, provider-level email settings being exposed to workspace users, and the live viewer layout becoming too small for practical use.

This pass fixes the system-level email settings exposure and improves the live browser stream handshake, initial frame delay, status messaging, and responsive layout. Some broader flow issues still need end-to-end verification against a fully configured local environment with working browser workers, object storage, and email provider credentials.

## Fixed in This Pass

| ID | Severity | Area | Finding | Fix |
| --- | --- | --- | --- | --- |
| BUG-1801 | High | Settings / Email digests | Global settings exposed Resend API key status, masked key, manual key input, and clear action even though email delivery is system-level configuration. | Removed provider key UI and write path from the Email delivery tab. |
| BUG-1802 | High | Settings / Email digests | Editable From address allowed user-level changes to deployment-owned sender configuration. | Replaced with read-only System sender display. Defaults to `Greenlight <noreply@greenlightyourapp.com>` when backend settings do not override it. |
| BUG-1803 | Medium | Settings / Verification email test | Verification test saved digest/provider settings before sending, coupling a test email to unrelated settings mutations. | Verification email test now only sends the test request with recipient and kind. |
| BUG-1804 | Medium | Backend email delivery | Missing provider error pointed users to `Settings -> Email digests`, but that setting is deployment-managed. | Updated error message to report deployment email provider configuration. |
| BUG-1805 | High | Live browser view | WebSocket connection could remain visually stuck on `Waiting for execution...` because the backend sent no immediate status payload. | Screenshot WebSocket now sends a status message immediately after accept, and periodic pings include a visible status message. |
| BUG-1806 | High | Live browser view | Live screenshots waited for the first sleep interval before attempting a frame, making startup feel slower than necessary. | Streamer now attempts capture immediately when watchers are connected and reduced default interval from 1.5s to 0.75s. |
| BUG-1807 | High | Live browser view UI | Default live view was only `w-80` with a 200px viewport, causing controls and browser content to feel cramped or go out of view. | Default panel is now responsive up to 720px wide, has wrapped controls, and supports near-fullscreen expansion. |
| BUG-1808 | Medium | Live browser view UI | Expand button had no restore state and the frame surface did not use the full available area consistently. | Added restore icon/state and full-size object-contained frame rendering. |
| BUG-1809 | Medium | Live browser observability | Frontend ignored backend `ping` messages and gave no connection state. | Added stream status badge and human-readable connection/waiting/streaming messages. |

## Open Bugs / Risks

| ID | Severity | Area | Finding | Recommended Next Step |
| --- | --- | --- | --- | --- |
| BUG-1810 | High | Demo app stub execution | User reports demo app stub executions are slow or fail to show live view. Code review found live stream startup issues fixed above, but complete demo execution needs browser-worker validation. | Run a full demo project execution with local backend, worker, and Playwright browser dependencies active. Capture HAR/logs if still slow. |
| BUG-1811 | High | Screenshots / reports | User reports screenshots not showing. The report and failing-step UI depend on generated artifact paths matching case IDs and object/local storage availability. | Execute a known failing test and verify `/api/executions/{id}/screenshots/{case_id}/{filename}` returns image bytes for report links. |
| BUG-1812 | High | Test executions | Live view and report quality rely on the runner keeping a live page registered. If the browser closes before screenshot capture, the viewer can still show only status messages. | Add execution telemetry for "no live page", "screenshot capture failed", and "artifact upload failed" events. |
| BUG-1813 | Medium | Timeline | Timeline text can still become hard to scan when events include long URLs, selectors, or error messages. Prior wrapping improvements reduce this, but dense events still need visual review. | Add a mobile and desktop visual regression case with long step/error text. |
| BUG-1814 | Medium | Onboarding / create project | Needs full browser validation for first-run project creation, app URL validation, and handoff to plan creation. | Run E2E create-project flow with a clean user/workspace. |
| BUG-1815 | Medium | Discovery / test plan creation | Needs end-to-end validation that accepted discoveries attach to the intended active or selected plan and display cleanly. | Run discovery generation and accept/reject flows with at least one multi-module plan. |
| BUG-1816 | Medium | Email delivery | Verification email can only be proven with a valid deployment `RESEND_API_KEY` and verified sender/domain. | Validate `/api/settings/test-email` in an environment where `RESEND_API_KEY` is present and sender domain is verified. |

## Visual Review Notes

- Email delivery settings are now less cluttered: the user-facing controls are recipient, frequency, enablement, and send-test actions only.
- Live browser view now has a wider default footprint, visible stream status, and a larger frame area.
- The live view toolbar wraps instead of overflowing horizontally.
- Full expansion uses viewport insets rather than a small fixed-width modal.

## Verification Plan

1. Backend unit tests for email fallback and live stream queue behavior.
2. Frontend component/page tests for execution detail, timeline, and API token regressions.
3. Frontend production build to catch JSX, import, and bundling issues.
4. Manual visual validation of Settings -> Email delivery and Execution detail -> Live browser view.
5. Full E2E execution validation once local backend worker, browser runtime, and email provider credentials are available.

## Acceptance Criteria

- Global Settings no longer exposes Resend API key input, masked key, clear action, or provider marketing text.
- Email delivery shows `Greenlight <noreply@greenlightyourapp.com>` as the system sender when no stored sender override exists.
- Verification email test does not mutate digest/provider settings.
- Live browser view shows a connection/waiting status immediately after opening.
- Live browser view controls remain visible in default and expanded layouts.
- Live frame streaming attempts the first capture immediately when a viewer is connected.

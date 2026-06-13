# Greenlight Recorder — Phase F-1

A Chrome Manifest V3 extension that captures user interactions and ships
them to Greenlight, where they're converted to a runnable
test case (deterministic, no AI in F-1).

## Features

- Click / input / change / submit / navigate capture.
- Semantic selector derivation (role+name → aria-label → data-testid → text → CSS).
- **Password masking client-side**: any input whose `type="password"`
  (or whose name/id/autocomplete looks password-y) is sent as
  `value: "<masked>"` with `masked: true`. The plaintext password
  never leaves the browser.
- Debounced inputs (one event per word, not per keystroke).
- Right-click context menu for `assert_text`, `assert_visible`,
  `assert_url`.
- Project + plan picker in the popup.
- ~50 KB total (well under the 300 KB cap).

## Install (load unpacked)

1. Build / clone the repo so you have `/app/extension/` on disk.
2. Open Chrome → `chrome://extensions/`.
3. Toggle **Developer mode** on (top-right).
4. Click **Load unpacked** → pick the `/app/extension/` directory.
5. The Greenlight Recorder icon appears in the toolbar.

## Sign in

1. In Greenlight, sign in to your account, then visit `/extension-auth`.
2. Click **Issue extension token** and copy the 24-hour JWT.
3. Click the Greenlight Recorder icon in Chrome.
4. Paste your **Greenlight URL** (e.g. `https://greenlightyourapp.com`) and the
   **Extension token**. Click **Sign in**.

## Record a session

1. Pick a project (and optionally a specific plan).
2. Optionally enter a case name ("Login flow", "Add to cart", …).
3. Click **Start recording**.
4. Drive your app. Inputs, clicks, navigations are captured automatically.
5. Right-click any element to add an `assert_text` / `assert_visible` /
   `assert_url` step.
6. Click **Stop & save as case**. The popup shows the new `case_id`
   and step count. Open Greenlight → your project → Plan tab → look
   under **Recorded → Recorded sessions** for the new case.

## Files

- `manifest.json` — MV3 manifest (storage / activeTab / contextMenus).
- `background.js` — service worker. Owns recording state + batches
  events to `{Greenlight URL}/api/extension/recordings/{id}/events` every ~1.5s.
- `content.js` — content script. Captures DOM events + masks passwords.
- `popup.html` / `popup.js` — sign-in, project picker, start/stop UI.

## Backend endpoints used

- `POST /api/auth/issue-extension-token`
- `GET  /api/auth/me` (token verification)
- `GET  /api/projects`
- `GET  /api/projects/{id}/plans`
- `POST /api/extension/recordings`
- `POST /api/extension/recordings/{id}/events`
- `POST /api/extension/recordings/{id}/finalize`

## Out of scope (Phase F-2)

- AI step generalisation (turning fragile selectors into resilient ones).
- In-app "Record new test" CTA on the project page.
- Chrome Web Store packaging + auto-update.

# Greenlight Recorder — Chrome Web Store submission

## One-liner (single-purpose)

Record clicks, inputs, and assertions in any web app and ship them to a
Greenlight, where they become maintainable Playwright tests.

## Listing copy (short)

> Click through your app — Greenlight turns your session into a
> maintainable Playwright test. Captures clicks, inputs, navigations
> and assertions, masks passwords client-side, and posts directly to
> your Greenlight backend.

## Listing copy (detailed)

Greenlight Recorder is the on-ramp for the Greenlight QA automation
platform. Sign in to your Greenlight tenant, paste a 24-hour token,
pick a project, and start recording. Every interaction becomes a
step in a runnable Playwright case. Passwords are masked in the
browser before any data leaves the page — plaintext never travels
over the wire. Right-click any element to add an assert_text /
assert_visible / assert_url step.

## Category

Developer Tools.

## Permissions justification

| Permission | Justification |
|---|---|
| `storage` | Persist sign-in details (Greenlight URL + extension token) and the active recording id between popup opens and SW restarts. |
| `activeTab` | Read the active tab's URL when the user clicks the action icon, so we can label recorded events with the page they happened on. |
| `tabs` | Send a context-menu "add assertion" message to the page the user right-clicked. |
| `contextMenus` | Provide the right-click "Greenlight: Assert text contains / Assert visible / Assert URL contains" entries. |
| `scripting` | Reserved for the upcoming "replay last recording inline" preview (Phase F-3). Not currently invoked, but listed because future updates will use it. |
| `host_permissions: <all_urls>` | The recorder must work on every site the QA team tests. We never read or transmit page data unless the user has explicitly clicked Start recording. |

## Privacy policy

Hosted at: `https://<your-greenlight-host>/privacy` (operator-configurable; replace with the canonical URL for your deployment before submission).

Key commitments:

- The extension only sends data when the user has explicitly clicked
  **Start recording**.
- Passwords (input fields with `type="password"` or names matching
  `password|passwd|pwd|secret`) are replaced with `"<masked>"` in the
  content script BEFORE leaving the browser.
- Recordings are sent only to the user-configured Greenlight URL under its `/api` routes.
- No telemetry. No third-party analytics.

## Screenshots (1280×800 PNG × 5)

Paths are placeholders; capture before submission:

- `marketing/screenshots/01-popup-signin.png`
- `marketing/screenshots/02-recording-active.png`
- `marketing/screenshots/03-context-assert.png`
- `marketing/screenshots/04-finalized-case.png`
- `marketing/screenshots/05-execution-result.png`

## Test account

For Web Store reviewers (this fork uses email/password auth, not Google
SSO):

- Greenlight URL: `https://<your-greenlight-host>` (set to the canonical public URL of your deployment)
- Email: `<set via reviewer email>`
- Password: `<set via reviewer email>`

Reviewer credentials are provided separately upon submission, not in
this repo. Email the Web Store contact thread for the active set.

Reviewer flow: open `https://<your-greenlight-host>/extension-auth`
after signing in, copy the issued extension token, paste it into the
extension popup, then start a recording on any test site.

## Build steps

```bash
bash /app/extension/build.sh
# Produces /app/extension/dist/greenlight-recorder-<version>.zip
```

The zip contains `manifest.json`, `background.js`, `content.js`,
`popup.html`, `popup.js`, and `icons/`. Documentation files
(`README.md`, `SUBMISSION.md`, `build.sh` itself) are excluded so the
uploaded bundle stays lean.

## Post-approval checklist

- [ ] Update `homepage_url` in `manifest.json` to the production
      Greenlight URL (currently the preview).
- [ ] Replace placeholder screenshots with real ones.
- [ ] Add a `"externally_connectable"` block when the in-app CTA
      starts using `chrome.runtime.sendMessage` from the Greenlight web
      app (Phase F-3).

# Greenlight Recorder — Phase F testing recipe

Covers Phase F-1 (record-and-replay scaffolding) **and** Phase F-2 (AI
generalisation + in-app CTA + Web Store packaging).

## Backend tests

```bash
cd /app/backend
# Phase F-1: 5 tests — JWT issuance, recording lifecycle, selector
# derivation, password masking, step shape.
python -m pytest tests/test_iter40_phaseF1_extension.py -v

# Phase F-2: 5 tests — LLM generalisation patches, fallback,
# user-name preservation, module placement, build-script zip.
python -m pytest tests/test_iter41_phaseF2_extension.py -v
```

Both suites hit the LIVE FastAPI server on `localhost:8001` plus the
real Mongo configured in `backend/.env`. Tests that exercise the LLM
monkey-patch `extension.generalizer._call_llm` so they don't burn real
OpenRouter credits in CI.

Final summary at the time of writing:
```
========================= 10 passed, 1 warning in 22.04s =========================
```

## End-to-end smoke (manual)

1. Sign in to Greenlight at the preview URL.
2. Visit `/extension-auth`. Copy the issued token + backend URL.
3. `bash /app/extension/build.sh` to produce
   `/app/extension/dist/greenlight-recorder-<version>.zip`.
4. In Chrome → `chrome://extensions/` → Developer mode ON → **Load unpacked** → pick `/app/extension/`.
5. Click the Greenlight Recorder toolbar icon. Paste the values. Sign in.
6. Pick a project, type a case name, click **Start recording**.
7. Drive `https://the-internet.herokuapp.com/login`:
   - Type `tomsmith` → Username
   - Type `SuperSecretPassword!` → Password (masked client-side)
   - Click the Login button
   - Right-click anywhere → **Greenlight: Assert URL contains…** → `/secure`
8. Click toolbar icon → **Stop & save as case**.
9. Open Greenlight → project → Plan tab. The new case appears with:
   - **Phase F-1 (deterministic)**: name `Recorded YYYY-MM-DD HH:MM`, in
     the auto-created **Recorded → Recorded sessions** group.
   - **Phase F-2 (with LLM key configured)**: cleaned `case_name`
     (e.g. *"Login as standard user"*), an `intent_md` paragraph, tags
     like `auth` / `smoke`, priority `high`, per-step descriptions,
     and the case may be moved into an existing module like
     **Authentication → Login** if one matches.

## In-app CTA acceptance recipe

1. Open Greenlight → any project → **Plan** tab.
2. Confirm a **Record new test** button is visible in the action bar
   (green camcorder icon, next to **Generate plan** / **Run all tests**).
3. Click it. A modal appears.
4. **Without the extension installed** → modal renders the install
   panel: amber banner + 3-step instructions + Chrome Web Store CTA +
   "Open setup guide" button linking to `/extension-auth`.
5. **With the extension installed** → modal renders the detected
   panel: emerald banner showing the extension version, 3-step
   instructions, and a single "Continue here" button.
6. Detection is wired via a `window.postMessage({source:
   "greenlight-extension", v: <version>, installed: true})` ping the
   content script emits on every page (and on host-page request).
7. Switch the Plan tab between Journey / Graph / List views — the CTA
   stays put because it lives in the shared sticky action bar.

## Privacy policy

`https://semantic-testing.preview.emergentagent.com/privacy` — public, no
auth required, styled identically to `/architecture` and `/changelog`.
Required for Chrome Web Store submission.

## Build script

```bash
$ bash /app/extension/build.sh
✅ Built /app/extension/dist/greenlight-recorder-0.1.0.zip
   name        : Greenlight Recorder
   version     : 0.1.0
   description : Click through your app — Greenlight turns your session into a maintainable Playwright test. (91/132 chars)
   size        : 22 KB
…
```

The zip contains `manifest.json`, `background.js`, `content.js`,
`popup.html`, `popup.js`, and `icons/icon16.png` /
`icon48.png` / `icon128.png`. README, SUBMISSION, and the build
script itself are excluded.

## What's MOCKED vs LIVE

- **Extension content script + popup**: LIVE — real DOM event
  capture, real password masking client-side.
- **Backend ingestion routes**: LIVE — real Mongo TTL on
  `recordings.ttl_at`, real JWT validation.
- **Generalisation LLM call**: LIVE in the running backend (uses real
  OpenRouter / Emergent fallback). MOCKED in pytest via
  `monkeypatch.setattr(gen, "_call_llm", …)` so CI doesn't burn
  credits.
- **Web Store submission**: NOT submitted — the build script produces
  the zip; the user uploads.

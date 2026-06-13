# Teams app package

Template for installing the Greenlight bot (D2 transport) as a proper
Teams app. Full walkthrough: [../teams-agent.md](../teams-agent.md).

1. Replace in `manifest.json`:
   - `{{MICROSOFT_APP_ID}}` — the App ID from your Azure Bot registration
     (appears twice: `id` and `bots[0].botId`).
   - `{{PUBLIC_HOST}}` — your Greenlight host, e.g. `app.yourcompany.com`
     (no scheme).
2. Add two icons next to it:
   - `color.png` — 192×192 full-color
   - `outline.png` — 32×32 transparent outline
3. Zip the three files (flat, no folder inside the zip):
   `manifest.json`, `color.png`, `outline.png`.
4. Teams → **Apps → Manage your apps → Upload an app**, or publish to
   your org catalog via the Teams admin center.

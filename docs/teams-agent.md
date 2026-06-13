# Teams chat agent — setup & usage

Chat with Greenlight from Microsoft Teams: ask for run status and
release-ready reports, propose runs or AI plan generation, and test
recent commits/PRs — without leaving the conversation. The agent
**proposes, you approve**: nothing executes until you approve it
in the thread, and every action lands in an audit trail.

## Two transports

| | A — Azure Bot (D2, recommended) | B — Outgoing Webhook (D1) |
|---|---|---|
| Where it works | Channels, group chats, **1:1 personal chat** | Channels only, must @mention |
| Approvals | **Approve / Cancel buttons** (Adaptive Cards) | Type `approve` / `cancel` |
| Run finished | **Posts the result card into the requesting thread** | Ask `status` yourself |
| Install | Teams app package (manifest) | Per-channel webhook + pasted token |
| Auth | Microsoft-signed JWT (App ID audience) | Shared HMAC secret |
| Operator cost | Azure Bot registration (free F0 tier) | None |

Both transports share the same brain — intents, RBAC re-checks,
approval TTLs, audit trail, and account links carry over between them.
You can run both at once; the bot is the better daily driver, the
outgoing webhook remains a zero-Azure fallback.

## Option A — Azure Bot setup (operator, once)

Prereq: the backend must be reachable from the public internet over
HTTPS (Microsoft calls your endpoint).

1. **Register the bot**: Azure Portal → *Create a resource* → **Azure
   Bot**. Pricing tier F0 is fine. Choose *Multi Tenant* (or *Single
   Tenant* — then also set `MICROSOFT_APP_TENANT_ID` below).
2. In the bot resource → **Configuration**:
   - Messaging endpoint: `https://<your-greenlight-host>/api/agent/teams/bot`
   - Copy the **Microsoft App ID**; under *Manage Password* create a
     **client secret** and copy its value.
3. In the bot resource → **Channels** → add **Microsoft Teams**.
4. In `backend/.env`, then restart:

   ```bash
   MICROSOFT_APP_ID=<app id>
   MICROSOFT_APP_PASSWORD=<client secret value>
   # Only for single-tenant registrations:
   # MICROSOFT_APP_TENANT_ID=<your tenant id>
   ```

   The receiver returns `503` until both are set — a deliberate
   "agent off" switch.
5. **Build the Teams app package**: copy
   [`teams-app-manifest/manifest.json`](teams-app-manifest/manifest.json),
   replace `{{MICROSOFT_APP_ID}}` and `{{PUBLIC_HOST}}` (e.g.
   `app.yourcompany.com`), zip it together with a `color.png` (192×192)
   and `outline.png` (32×32) icon.
6. **Install it**: Teams → *Apps* → *Manage your apps* → *Upload an
   app* → upload the zip (or publish to your org catalog so anyone can
   install it). Works in personal chat immediately; add it to channels
   like any app.

Secret hygiene: the client secret expires (max 24 months) — put a
rotation reminder next to your other credential rotations
(SECURITY.md checklist).

## Option B — Outgoing Webhook setup (operator, once per team)

1. In Teams: team **⋯ → Manage team → Apps → Create an outgoing
   webhook** (name it `Greenlight`).
2. Callback URL: `https://<your-greenlight-host>/api/agent/teams/messages`
3. Teams shows a **security token once** — copy it.
4. In `backend/.env`:

   ```bash
   TEAMS_OUTGOING_WEBHOOK_SECRETS=<token>     # comma-separate for multiple teams
   ```

5. Restart the backend. The receiver returns `503` until the secret is
   set.

Shared knobs (both transports):

```bash
AGENT_CHAT_RATE_LIMIT_PER_MIN=20           # per linked user; 0 disables
AGENT_LINK_ATTEMPTS_PER_10MIN=5            # link-code brute-force guard
AGENT_ACTIONS_TTL_DAYS=0                   # 0 = keep audit forever
```

## Linking your account (each user)

1. Greenlight → **Settings → Teams agent → Generate link code**
   (codes are one-time, 15-minute TTL).
2. In Teams, message the bot: `link GL-XXXXXX` (in channels, @mention
   it first: `@Greenlight link GL-XXXXXX`).
3. The chat now acts with **your existing Greenlight role** — never
   more. Revoke any binding from the same Settings tab.

## Commands

| Say | Does |
|---|---|
| `help` | Capability list |
| `projects` | Projects you can access |
| `use <project>` | Set this chat's default project |
| `status [project]` | Latest run status + replay link |
| `report [project]` | Plain-language release readout (agent summary) |
| `run [project]` | **Proposes** a run → Approve/Cancel buttons (or type it) |
| `generate plan [project]` | **Proposes** AI discovery + plan generation |
| `test pr 42 [project]` | **Proposes** diff analysis + targeted testing of a PR |
| `test last 3 commits [project]` | Same, for a batch of recent commits |
| `usage [project]` | LLM spend, last 30 days |
| `unlink` | Disconnect this chat |

Approvals expire after 10 minutes. Anything that mutates state
(run, plan generation, change testing) re-validates your org role at
execution time.

On the bot transport, approving a run closes the loop: when the run
finishes, the agent posts the pass/fail card **into the same thread**
with a link to the full report — no polling.

## 🤖 Auto QA Monitor (Outgoing Webhook)

Using the `TEAMS_OUTGOING_WEBHOOK_SECRETS` transport, you can send a
message describing a requirement, bug, or feature and the bot will
**automatically**:

1. Extract structured test requirements via LLM
2. Generate a full **Test Plan** (positive, negative, edge, regression cases)
3. Schedule and execute the tests
4. Post the Pass/Fail report back to the traceability log

**How to trigger it** — prefix your message with any of these:

| Prefix | Example |
|---|---|
| `bug:` | `bug: checkout crashes with expired card` |
| `feature:` | `feature: add CSV export button to dashboard` |
| `feature request:` | `feature request: filter users by name` |
| `qa this:` | `qa this: the new payment flow handles 3DS auth` |
| `test this:` | `test this: admin can bulk-delete users` |
| `we need to` | `we need to support dark mode on the settings page` |
| `please add` | `please add rate limiting to the login endpoint` |
| `please fix` | `please fix the broken pagination on the reports tab` |

You need **editor or higher** role on the target project. Set a default
project first with `use <project>` so the monitor knows where to create
the test plan.

No approval is needed — these messages are self-describing requirements
that bypass the propose→approve gate. Track executions in
**Project → Executions** or ask `status <project>`.


## Audit & cost

Every handled intent writes an `agent_actions` row (input, outcome,
approval state, linked execution) — visible under **Settings → Teams
agent → Agent audit trail**. LLM calls made on your behalf are logged
to the usage ledger like any other call.

## Security model (bot transport)

- Inbound requests must carry a Microsoft-signed JWT: RS256 against
  Microsoft's published JWKS, issuer `api.botframework.com`, audience =
  your App ID, expiry enforced, and the token's `serviceurl` claim must
  match the activity. Invalid tokens are rejected before any handling.
- Proactive posts only ever target a `serviceUrl` captured from a
  JWT-verified inbound activity — never a URL from unauthenticated
  input.
- Identity, RBAC and the propose→approve gate are the same code path
  as D1; the transport changes, the guardrails don't.

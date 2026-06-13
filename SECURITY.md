# Security Policy

## Supported versions

Greenlight is pre-1.0 and ships from `main`. Only the latest commit
on `main` receives security updates. Pinned forks of older commits
are not supported.

| Version | Supported |
|---|---|
| `main` (latest) | ✅ |
| anything older | ❌ |

## Reporting a vulnerability

Email **security@greenlightyourapp.com** with:

1. A short summary of the issue.
2. Steps to reproduce (or a minimal PoC).
3. The commit SHA you tested against.
4. Your name / handle for credit, if you want one.

Please **do not** open a public GitHub issue, post on Discord, or
tweet about the issue until we've agreed on a disclosure window.

### What you can expect

| Step | Target |
|---|---|
| Acknowledgement | within 3 business days |
| Triage + severity assignment | within 7 business days |
| Fix + coordinated disclosure | within **90 days** (standard) |
| Faster disclosure | for actively-exploited or trivially-exploitable issues |

If 90 days isn't enough (legitimate engineering reason), we'll let
you know and propose a new date in writing.

### Bounty

There's no formal bounty programme yet. We'll publicly credit you in
the release notes and `SECURITY.md` thanks list unless you ask us not
to. If you'd like a bounty programme to exist, say so in the report —
we're tracking demand.

## Out of scope

The following are **not** considered Greenlight security issues:

- Self-hosted misconfiguration (e.g. exposing `MONGO_URL` in a public
  bucket, running with default `ADMIN_PASSWORD`, leaving CORS open to
  `*`).
- Vulnerabilities in third-party dependencies that we expose only as
  optional surface (e.g. Resend, OpenRouter, S3) — report those
  upstream.
- Findings against ephemeral developer preview deployments — those are
  not Greenlight production; only findings against your own self-hosted
  production deployments are in scope for triage by the maintainer.
- Social engineering of project maintainers.
- Denial-of-service requiring privileged access or already-authenticated
  users with the relevant role (e.g. an admin can DOS the worker queue —
  this is intended).

## Defensive features already in place

If you're auditing the codebase, the following protections exist (and
bypasses of any of them count as in-scope):

- **Passwords**: bcrypt hashing (cost factor 12+, `backend/auth.py`)
  with peppered salting on registration.
- **JWT**: HS256 with a per-environment `JWT_SECRET`, 7-day session
  expiry, `jti` tracked for explicit revocation in `revoked_tokens`.
- **Cookies**: `HttpOnly`, `Secure`, `SameSite=Lax`; double-submit
  **CSRF** token required on every mutating request from the cookie
  flow (`backend/auth.py: csrf_token_for / require_csrf_if_cookie_auth`).
- **Credential storage**: per-project login secrets and integration
  tokens are encrypted at rest with **Fernet** (`AUTH_ENCRYPTION_KEY`,
  `backend/crypto_service.py`).
- **Brute-force protection**: `login_attempts` collection tracks
  failed logins per email and locks the account after the configured
  threshold (`backend/auth.py`).
- **Audit log**: every privileged action writes to `audit_logs`
  (`backend/audit.py`); admin-only and append-only.
- **Redaction**: `backend/redactor.py` strips known secret values out
  of every persisted step log, console line, and network trace before
  it hits Mongo — so screenshots / replays never echo a password back
  to the UI.
- **RBAC**: `backend/rbac.py` + role checks in `routes/projects/*`
  enforce org-scoped access.
- **SAML SSO**: optional, via `python-xmlsec` (`backend/saml_routes.py`).
- **CORS**: explicit allowlist via `CORS_ORIGINS` env var, no
  wildcard fallback.

## Reporters wall

*(empty for now — first reporter gets the top spot)*

---

## Pre-deployment checklist

Before exposing a Greenlight deployment to the public internet, walk
through this list. None of the items are negotiable — every one
addresses a sharp edge that ships in the repo for local-dev
convenience.

- [ ] **Rotate the admin password.** The repo ships with a
      `change-me-strong` placeholder in `backend/.env.example` and the
      local `.env` uses a known-weak demo password
      (`QassistAdmin!2026`). Set `ADMIN_PASSWORD` to a fresh
      high-entropy value (`python -c "import secrets;
      print(secrets.token_urlsafe(24))"`) **before** the first boot
      against a publicly-reachable URL. The seed in `backend/auth.py`
      is idempotent — it will re-hash the new value cleanly.
      **Enforced since v1.4.0**: `GREENLIGHT_ENV=production` refuses
      to boot while `ADMIN_PASSWORD` is one of the shipped defaults.
- [ ] **Disable demo-user seeding.** Set `SEED_DEMO_USERS=false`
      (or leave it unset — the default in `server.py` is "production
      safe") so `admin+greenlight@makerbay.xyz` and
      `testuser+greenlight@makerbay.xyz` are NOT created on startup.
      Local dev keeps `SEED_DEMO_USERS=true` in the gitignored `.env`.
- [ ] **Rotate `JWT_SECRET` and `AUTH_ENCRYPTION_KEY`.** The two
      template values in `.env.example` are explicit placeholders.
      Generate fresh per-deployment values; never share them across
      environments.
- [ ] **Verify your Resend sender domain.** See *Production email
      delivery* below. Until the domain is verified, invite emails
      will fail silently and the UI falls back to the per-invite
      copy-link affordance.
- [ ] **Lock down CORS.** Set `CORS_ORIGINS` to the explicit list of
      origins you trust. The default in `.env.example` is
      `http://localhost:3000` — strip it from prod.
- [ ] **Confirm `FRONTEND_PUBLIC_URL`** is your production URL —
      invite emails and OAuth callbacks use it to build links.
- [ ] **Rotate `OPENROUTER_API_KEY` to a production key with usage
      limits.** Do NOT reuse the dev/local key. Create a dedicated
      key at <https://openrouter.ai/keys>, set a **monthly spend
      cap** (we recommend $25 to start — every NL→Plan / fix-with-AI
      call hits this budget), and update the value in your prod
      `.env`. The dev key shipped in this repo is rate-limited but
      not spend-capped; running it against a public URL exposes the
      account to LLM-bill spikes.
- [ ] **(v1.1.x) Set or rotate `TEAMS_OUTGOING_WEBHOOK_SECRETS`.** The
      Teams chat agent's inbound receiver is OFF (503) until this is
      set. To rotate: create a NEW outgoing webhook in Teams, append
      its token (comma-separated) alongside the old one, confirm the
      new webhook works, then remove the old token and delete the old
      webhook in Teams. Multiple tokens are supported precisely so
      rotation needs no downtime.
- [ ] **(v1.1.x) Confirm every inbound webhook has a secret.** The
      GitHub / Azure DevOps / Jira / Linear inbound handlers all
      REQUIRE a configured secret and return 400/401 otherwise — but a
      project with no `webhook_secret` simply can't receive triggers,
      so set one per project (Settings → GitHub) before wiring CI.
- [ ] **(v1.1.x) Review agent rate limits.** `AGENT_CHAT_RATE_LIMIT_PER_MIN`
      (default 20/min per linked user) and `AGENT_LINK_ATTEMPTS_PER_10MIN`
      (default 5 — brute-force guard on `link GL-XXXXXX` codes). Set
      `AGENT_ACTIONS_TTL_DAYS` only if your compliance posture allows
      audit-trail expiry (default keeps it forever).

---

## Teams chat agent — threat model (v1.1.x)

The agent (`backend/agent_chat.py`, `POST /api/agent/teams/messages`)
expands the unauthenticated surface; these are the controls:

| Threat | Control |
|---|---|
| Forged inbound messages | Teams outgoing-webhook **HMAC-SHA256** over the raw body, verified against `TEAMS_OUTGOING_WEBHOOK_SECRETS` (constant-time compare; multiple tokens for rotation). Unset secret = receiver returns 503. |
| Account takeover via link codes | Codes are one-time, 15-min TTL, 6 chars from a 31-symbol alphabet (~887M space), consumed atomically; per-chat-identity limiter (5 attempts/10 min) makes brute force impractical. Bindings are listed + revocable in Settings → Teams agent. |
| Privilege escalation | A binding only ever carries the linked user's existing org role; every mutating intent (run / generate plan / test changes) **re-validates the role at execution time**. The agent proposes — nothing executes without an explicit `approve` reply (10-min expiry). |
| Cost abuse (LLM) | Per-user chat rate limit (default 20/min), intent fast-paths that skip the LLM, and every call logged to the `llm_usage` ledger. |
| Repudiation | Every handled intent writes an `agent_actions` audit row (input, outcome, approval state, linked execution); optional TTL via `AGENT_ACTIONS_TTL_DAYS` (default: keep forever). |
| Data exfiltration | Replies contain only data the bound user could already read in the UI; all state stays in the deployment's Mongo. |

Related v1.1.x surfaces: **take-control** (`WS /ws/control/{id}`)
requires editor role via the same stream-token/cookie auth as the
screenshot stream and only works while a run is live; the **managed-cloud
waitlist** (`POST /api/waitlist`) is validated + per-IP rate-limited and
stores nothing but the email.

---

## Cloud / production deployment runbook (W2-1)

For any cloud or production self-host deployment (the path to c) PR/commit
triggers and d) Teams agent), follow the full repeatable runbook:

**`analysis-3.0/w2-1-cloud-deployment-runbook.md`**

It covers:
- Mongo Atlas (backups + retention, C1)
- Artifact storage (S3 + lifecycle, C2)
- Runner image + chromium bootstrap (C3)
- Health checks (liveness vs deep, C4)
- OpenRouter / key rotation (C5)
- Worker monitoring + stuck alerts (C6)
- docker compose / k8s (C7)
- **Mandatory exit criteria:** Successful restore-from-backup drill (document the exact commands you used for your provider).

Cross-reference with the pre-deployment checklist above and
`analysis-2.0/06-pre-launch-gates.md` (Gate C) + `analysis-2.0/08-operator-checklist.md`.

Do the restore drill at least once before relying on the deployment for
real PR-driven testing or agent usage.

---

## Production email delivery

Greenlight uses [Resend](https://resend.com) for transactional email
(invites, password resets, scheduled digests). Until the sender
domain is verified, every send is rejected with `403 The domain is
not verified`, and the UI degrades gracefully — invite rows surface
the "Copy link" affordance per Phase 9.3.

### One-time setup

1. **Create a Resend account** and add `greenlightyourapp.com` (or
   your own domain) as a sender at <https://resend.com/domains>.
2. **Add the DNS records** Resend prints out. They will be:
   - One `MX` record for return-path (`feedback-smtp.<region>.amazonses.com`).
   - One `TXT` SPF record (`v=spf1 include:amazonses.com ~all`).
   - Two `CNAME` DKIM records (`resend._domainkey.…`).
3. **Wait for propagation.** Resend's verifier usually clears in
   under 15 min for most registrars. Refresh the dashboard until the
   domain row goes green.
4. **Set the from-address** in `backend/.env`:
   ```
   RESEND_FROM_ADDRESS=Greenlight <invites@greenlightyourapp.com>
   ```
   The default in `.env.example` is `delivered@resend.dev` which only
   delivers to Resend's smoke-test inbox — useful for development,
   useless for real users.
5. **Smoke test.** Send one real invite to a mailbox you control via
   the org Settings → Members tab. Confirm DKIM-`pass` in the email
   headers (Gmail → ⋮ → Show original → `Authentication-Results`).

### Fallback when the domain isn't verified

The Phase 9.3 invite endpoint catches the `403` from Resend, logs
the failure as `email_delivery_failed`, and **still creates the
invite row** with a usable token. Admins see an amber-ring pulse on
the affected invite + a "Copy link" button on each row — they can
manually share the secure invite URL out-of-band (Slack, in-person,
etc.) until DNS clears.

### Rotation

If you re-key the domain or migrate Resend accounts:

1. Update `RESEND_API_KEY` in the active `.env`.
2. Restart the backend (`sudo supervisorctl restart backend`).
3. Re-verify any in-flight invites with the new key by re-sending
   from the UI — old invite tokens remain valid; only the email
   delivery path changes.

Last updated: 2026-05-29

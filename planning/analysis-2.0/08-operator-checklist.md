# Operator checklist — Wave 0 (self-host + cloud)

Complete before exposing Greenlight on a public URL.

## Secrets & bootstrap

- [ ] Generate `JWT_SECRET`: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
- [ ] Generate `AUTH_ENCRYPTION_KEY`: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- [ ] Set strong `ADMIN_PASSWORD` (never use documented dev defaults)
- [ ] `SEED_DEMO_USERS=false`
- [ ] `GREENLIGHT_ENV=production`

## Network & CORS

- [ ] `CORS_ORIGINS=https://your-frontend.example` (comma-separated, no `*`)
- [ ] `PUBLIC_BASE_URL=https://api.your-domain.example`
- [ ] `FRONTEND_PUBLIC_URL=https://app.your-domain.example`
- [ ] `ALLOW_LOCALHOST_TARGET_URLS` unset or `false` in production

## OAuth SSO (optional)

- [ ] Google Cloud OAuth client — redirect URI: `{PUBLIC_BASE_URL}/api/auth/sso/google/callback`
- [ ] GitHub OAuth app — callback: `{PUBLIC_BASE_URL}/api/auth/sso/github/callback`
- [ ] Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`

## LLM & storage

- [ ] `OPENROUTER_API_KEY` set
- [ ] MongoDB URI + backups configured
- [ ] S3 or disk volume sized for screenshots/traces

## Verify after deploy

- [ ] Login + SSO (if configured)
- [ ] Create project with production URL (SSRF blocked for metadata IPs)
- [ ] Run execution — timeline SSE connects (stream token)
- [ ] Live viewer WebSocket connects with token
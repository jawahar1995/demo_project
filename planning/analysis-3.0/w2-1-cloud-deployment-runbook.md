# W2-1: Cloud Deployment Runbook (single-region)

**Priority:** a) bug fixes / ops readiness (and enabler for c) and d))  
**Effort:** M (per analysis-2.0/05)  
**Status:** Documented (this runbook). Implementation of the runbook itself is operator action + future k8s/Helm polish.  
**Why this matters (importance for the user who asked):**  

This is the repeatable, production-grade way to get Greenlight onto a public or team cloud URL **after** Wave 0 (security) and Wave 1 (personality/features). Without it:

- You risk the exact "reputational risk" called out in analysis-2.0/05 and 06: deploying before SSE/WS auth, SSRF, crypto, etc. are locked (but those are now done in rc3).
- Hot executions grow unbounded (C1), screenshots fill disk/S3 without lifecycle (C2).
- First runs on new deploys are slow (no chromium pre-bootstrap).
- Health probes lie (liveness vs real readiness during startup hooks).
- No proven restore-from-backup drill (explicit Gate C exit criteria).
- OpenRouter spend can explode without rotation procedure + caps.
- Worker queue can have stuck executions without monitoring/alerts.
- Reproducible deploys (docker compose for dev, Helm for prod) are missing, so "it worked on my laptop" becomes "the cloud one is different".

Doing c) (PR-triggered discovery/plan/test/report/summary on GitHub/Azure commits) or d) (Teams chattable agent that acts on recent PRs, does discovery, creates projects, gives reports) on an unreliable cloud instance turns every external user or team member into an incident. This runbook + the operator checklist makes the platform **trustworthy** for those use cases.

It also directly satisfies Gate C (Operational) in analysis-2.0/06-pre-launch-gates.md and the cloud path in the dependency graph (W0 + W2-1 → CLOUD).

**Scope:** Single-region (simple, cost-effective for most teams). Mongo Atlas (managed, backups), VM or small k8s, S3-compatible object storage. Future: multi-region, full Helm chart (see Wave 4 in 2.0).

---

## 1. Prerequisites (must have Wave 0 complete)

- All Wave 0 items from analysis-2.0/05 (deepcopy fixed in rc3, RBAC on events/streams/screenshots/VNC/storage, SSRF url_validation, prod CORS, encrypt_secret fail-closed, etc.).
- Operator has walked the pre-deployment checklist in `SECURITY.md` at least once (ADMIN_PASSWORD rotated, SEED_DEMO_USERS=false in prod, strong JWT_SECRET + AUTH_ENCRYPTION_KEY, etc.).
- You have:
  - A MongoDB Atlas cluster (M10 or better recommended for prod).
  - A VM (e.g. AWS t3.medium / GCP e2-medium, Ubuntu 22.04+) **or** a k8s cluster (EKS/GKE/AKS or self-managed).
  - S3 bucket (or MinIO / compatible) with access key + secret.
  - OpenRouter key with monthly spend cap set (recommend $25–100 to start).
  - Resend account + verified sending domain (for invites/digests).
  - (Optional but recommended) Domain + TLS (Caddy, nginx, or cloud LB).

See `analysis-2.0/08-operator-checklist.md` and `SECURITY.md#pre-deployment-checklist`.

---

## 2. Mongo Atlas Setup (C1 + indexes)

1. Create project/cluster in Atlas (single region, e.g. us-east-1).
2. Create database user with strong password (readWrite on your db name, e.g. `greenlight`).
3. Network access: add your VM/k8s node IPs or use VPC peering / Atlas private link for prod.
4. Connection string: `mongodb+srv://user:pass@cluster.../greenlight?retryWrites=true&w=majority`
5. Backups: Enable cloud backups, set retention policy (e.g. 7 daily + 4 weekly).
6. After first deploy, run the index bootstrap (it happens on startup, or manually via the ensure_indexes endpoints if exposed).

**Hot collection note (from 2.0):** Executions, case_runs, llm_usage grow fast. Consider TTL indexes later (see Wave 4 auto-archive idea).

---

## 3. Artifact Storage (C2)

- Create S3 bucket: `greenlight-artifacts-yourorg` (or use existing).
- Lifecycle rule: delete/transition objects older than 90–180 days (or move to Glacier).
- CORS if you ever do direct browser uploads (currently server-mediated).
- Env:
  ```
  STORAGE_BACKEND=s3
  S3_ENDPOINT=  # blank for AWS, or https://minio... for compatible
  S3_BUCKET=greenlight-artifacts-yourorg
  S3_ACCESS_KEY=...
  S3_SECRET_KEY=...
  S3_REGION=us-east-1
  ```
- Local/dev fallback: `STORAGE_BACKEND=local` + `LOCAL_STORAGE_DIR=/data/artifacts` (volume mount).

Current code in `backend/runner/artifacts.py` (and storage/ dir) handles upload/download of screenshots, traces, videos, etc.

---

## 4. Compute & Runner Image (C3 + C7)

### Option A: Simple VM (recommended for first cloud)

1. Provision Ubuntu 22.04+ VM.
2. Install docker + docker-compose.
3. Clone the repo (or use a deploy key).
4. Create `/opt/greenlight/.env` from `.env.example` (see full list in section 6).
5. `docker compose -f docker-compose.yml up -d` (the root one was enhanced in W1-4 for Mongo + API + UI + Playwright).
6. Or build custom: use `Dockerfile.backend` + `Dockerfile.frontend`, run uvicorn + the worker separately, or use the existing worker_main.

Chromium: The startup hook in server.py calls browser_bootstrap to pre-install. First run after deploy will be slower if not pre-cached in the image.

**Systemd or supervisor** to keep containers up.

### Option B: Kubernetes (future Helm)

- Deployments for api, worker(s), frontend (or ingress).
- ConfigMap/Secret for the .env values.
- PersistentVolume for local storage fallback (or always S3).
- CronJob for any maintenance.
- See future self-host Helm chart in 2.0 Wave 4.

Current Dockerfiles are multi-stage and suitable for k8s.

---

## 5. Health, Monitoring & Alerts (C4, C6)

- Liveness: `GET /api/health` → 200 fast, no DB. (Used by k8s probes.)
- Deep: `GET /api/health/deep` → pings Mongo (2s timeout). Use for manual triage / alerting, **not** k8s readiness (slow Atlas would flap the pod).
- Worker monitoring: The `zombie_reconciler.py` and stuck execution alerts via notify_service already exist (partially built per 2.0).
- Add external monitoring:
  - Prometheus + node-exporter + mongo-exporter.
  - Alert on high queue depth, many zombies, high LLM cost (tie to the new W2-3 usage data), disk/S3 usage.
  - Log aggregation (Loki, CloudWatch, etc.).
- Startup: App serves /health immediately; heavy work (migrations, index ensure, chromium bootstrap, scheduler) happens in background. See server.py `@app.on_event("startup")`.

**Small improvement done as part of this ops pass:** (if we do a tiny code change) Clarify health comments or add a `startup_complete` flag exposed on /health if desired. (Current design per the 2.0-era comments is intentional: probes must not block on startup.)

---

## 6. Full Environment Variables (prod set)

Copy from `backend/.env.example` + `docker-compose.yml` comments. Critical prod ones:

```
GREENLIGHT_ENV=production
JWT_SECRET=... (48+ bytes, generated)
AUTH_ENCRYPTION_KEY=... (Fernet key)
ADMIN_PASSWORD=... (strong, rotated — never the example)
SEED_DEMO_USERS=false

MONGO_URI=mongodb+srv://...

PUBLIC_BASE_URL=https://api.yourdomain.com
FRONTEND_PUBLIC_URL=https://app.yourdomain.com
CORS_ORIGINS=https://app.yourdomain.com

OPENROUTER_API_KEY=... (with spend cap)
RESEND_API_KEY=...
RESEND_FROM_ADDRESS=Greenlight <invites@yourdomain.com>

STORAGE_BACKEND=s3
S3_... (as above)

# Optional but useful
ALLOW_LOCALHOST_TARGET_URLS=false
NL_PLAN_RATE_LIMIT_PER_MIN=10
```

Generate secrets with the commands in `analysis-2.0/08-operator-checklist.md` and `SECURITY.md`.

---

## 7. Deploy Steps (repeatable)

1. Provision infra (Atlas + VM/S3 or k8s).
2. Set secrets in a secure store (or .env on VM, never committed).
3. `git clone` (or image-based deploy).
4. `docker compose up -d` (or `kubectl apply`).
5. Watch logs: `docker compose logs -f backend worker`.
6. Hit `https://api.../api/health` and `/api/health/deep`.
7. Login with the rotated admin, create org/project, run a test.
8. Verify: SSE works (live timeline), screenshots land in S3, emails via Resend, no 501s on public routes, SSRF blocked for metadata IPs.

**One-time after first boot:** Run the restore-from-backup drill (export a small execution + artifacts, nuke the cluster temporarily or point to a new one, restore, confirm everything appears).

---

## 8. Key Rotation Procedures (C5 + security)

- OpenRouter: Create new key in OpenRouter with cap, update env, restart backend. Old calls fail gracefully? Test.
- JWT / encryption key: Requires re-issuing sessions / re-encrypting stored secrets (see crypto_service). Plan a maintenance window.
- Resend: Rotate key, verify domain still good.
- Admin password: Use the settings UI or direct DB hash if needed.
- Document the exact steps + test in a staging env first.

See `SECURITY.md#rotation`.

---

## 9. Worker Queue & Stuck Executions

- Existing: scheduler, worker_main, zombie_reconciler, notify on stuck threshold.
- Alerts: Wire the existing "send test routing alert" or the stuck notify to your PagerDuty/Slack/etc.
- Monitor queue length via the admin workers endpoint (if exposed) or logs.

---

## 10. Backup & Restore Drill (Exit Criteria)

**Mongo:**
- Atlas automated snapshots.
- Manual: `mongodump` / `mongorestore` using the URI.
- Test: Dump → restore to a fresh Atlas cluster or local Mongo → point a test Greenlight instance at it → login + see your projects/executions/artifacts metadata.

**Artifacts (S3):**
- Versioning + cross-region replication if you want.
- Test: Delete a screenshot from S3 → confirm the UI shows "missing" gracefully or re-capture on re-run.

**Full drill (do this at least once):**
1. Note current state (a couple of executions with screenshots/traces).
2. Snapshot Mongo.
3. Backup S3 objects (or just rely on versioning).
4. Destroy/recreate the compute + point at a fresh Mongo (or restore).
5. Restore Mongo snapshot.
6. Re-deploy the app.
7. Verify you can see the old executions + their artifacts (S3 is external, so they should just appear).
8. Run a new test to confirm writes still work.

Document the exact commands you used in your team's runbook (this file + your infra specifics).

---

## 11. Scaling & Future

- Horizontal: Run multiple worker replicas (the queue + redis? or mongo-backed is the current design).
- Vertical: Bigger VM for more parallel browsers.
- k8s: Add HPA on workers, proper ingress, cert-manager.
- Multi-region / HA: Later (Wave 4 ideas).
- Cost control: The W2-3 per-org usage tab (now implemented) + per-user rate limits are your friends.

---

## 11.5. Custom-domain attachment (cloud-agnostic)

When you've deployed Greenlight on your own infrastructure and want to front the instance behind a custom domain (e.g. `greenlightyourapp.com`):

### 11.5.1 Prerequisites

- A successful Greenlight deployment (backend reachable on `http(s)://<your-host>:<port>` — see §3–§9 of this runbook).
- A reverse proxy or load balancer terminating TLS in front of the backend (Caddy, nginx, HAProxy, AWS ALB, GCP HTTPS LB, k8s ingress-nginx, Cloudflare Tunnels, etc.).
- Registrar access for the target domain (any DNS provider).
- All Wave 0 + Wave 1 + earlier sections of this runbook complete.

### 11.5.2 Step-by-step

1. **Decide canonical host.** Most operators pick the apex (`greenlightyourapp.com`) over `www`. Pick one; you will 308-redirect the other.
2. **Configure DNS at your registrar.** Create:
   - `A` record(s) on `@` pointing at your load balancer / VM public IP(s).
   - `CNAME` (or second `A`) for `www` pointing at the same target (or directly at the apex via `ALIAS`/`ANAME` if your DNS provider supports it).
   - Keep MX records (email) intact.
3. **Issue TLS certificate.** Your reverse proxy provisions HTTPS:
   - **Caddy:** automatic — just `greenlightyourapp.com, www.greenlightyourapp.com { reverse_proxy localhost:8001 }`.
   - **nginx + certbot:** `certbot --nginx -d greenlightyourapp.com -d www.greenlightyourapp.com`.
   - **k8s:** use `cert-manager` with `Issuer: letsencrypt-prod` and an `Ingress` resource.
   - **Cloud LB:** attach a managed certificate (ACM on AWS, Google-managed cert on GCP, App Service cert on Azure).
4. **Wait for HTTPS to come up.** Expect 5–15 min for DNS + cert issuance; up to 24 h worst case if DNS records are slow to propagate. Verify:
   ```bash
   dig greenlightyourapp.com +short
   dig www.greenlightyourapp.com +short
   curl -I https://greenlightyourapp.com
   ```
5. **Flip backend env vars to the new domain.** In `backend/.env`, swap to the pre-staged values (see the `Custom-domain post-deploy values` block at the bottom of the file):
   - `FRONTEND_PUBLIC_URL=https://greenlightyourapp.com`
   - `CORS_ORIGINS=https://greenlightyourapp.com,https://www.greenlightyourapp.com` (tighten from any wildcard)
   - `CANONICAL_HOST=greenlightyourapp.com` (enables the apex-canonicalization middleware)
   - `STRIPE_SUCCESS_URL=https://greenlightyourapp.com/pricing?success=1`
   - `STRIPE_CANCEL_URL=https://greenlightyourapp.com/pricing?canceled=1`
   Restart: `sudo supervisorctl restart backend` (or whatever process manager you use — `systemctl restart greenlight-backend`, `kubectl rollout restart deployment/greenlight-backend`, `docker compose restart backend`, …).
6. **Verify the redirect.** `curl -I https://www.greenlightyourapp.com/` should return `308 Permanent Redirect` to `https://greenlightyourapp.com/`. The redirect is handled by the `_canonical_host_redirect` middleware in `backend/server.py` (opt-in via `CANONICAL_HOST`; no-op when unset).

### 11.5.3 Why the canonical-host middleware (not a reverse-proxy rule)

You *can* do the apex/www canonicalization in your reverse proxy (Caddy `redir`, nginx `return 308`, ingress annotation, etc.) and many operators will. The middleware is provided so:

- **Method-preserving by default.** Uses HTTP 308 so POST webhooks (GitHub, Azure DevOps, Jira, Linear, Stripe) survive — easy to get wrong with `return 301` in nginx.
- **No proxy required.** Works in single-VM deploys where the backend is exposed directly behind only TLS-termination, with no L7 rewrite layer.
- **One source of truth.** Travels with the deploy config; no drift between DNS, proxy, and code.

If your reverse proxy already enforces canonicalization, leave `CANONICAL_HOST` unset — the middleware is a no-op when unconfigured.

### 11.5.4 Common pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| Domain not resolving after 15 min | Stale `A` / `CNAME` records or low TTL not yet expired | Verify with `dig +trace`, lower TTLs in advance of cutovers |
| Mixed-content warnings in browser | Hardcoded `http://localhost` or stale `REACT_APP_BACKEND_URL` | Frontend resolves API base to `window.location.origin` by default; double-check `/app/frontend/.env` |
| CORS blocked after tightening | Missed `www` or Stripe/OAuth callback domain | Add the missing host to `CORS_ORIGINS` |
| Stripe checkout returns to wrong URL | Forgot to swap `STRIPE_SUCCESS_URL` / `STRIPE_CANCEL_URL` | Uncomment them in `.env`, restart backend |
| Webhook from GitHub stops working | Webhook URL still points at old host | Update webhook target URL in repo settings |
| Auth/SSO redirects break | Old OAuth callback URL registered with provider | Re-register callback URL on each OAuth provider (Google, GitHub, SAML IdP) |
| TLS handshake fails | Cert issued for apex but not `www` (or vice versa) | Reissue cert with both SAN entries |

### 11.5.5 Gate-C addendum

For Gate C exit, in addition to the existing restore-from-backup drill, log:

- Date of domain attach + DNS propagation timestamp (`dig` snapshot).
- TLS cert issuer + expiry (Let's Encrypt 90-day cycle requires automated renewal — confirm your provisioning tool handles it).
- Verified `308` redirect for `www` → apex (or whichever direction you picked).
- All five env vars in §11.5.2 step 5 flipped and committed (or recorded in deploy config).
- Webhook endpoints in GitHub / Azure DevOps / Jira / Linear / Stripe re-pointed to the new domain.

---

## 12. Troubleshooting

- Chromium not found on first run: The bootstrap hook should handle it; fallback is on-demand install (slow).
- Mongo connection: Check Atlas IP whitelist + SRV vs non-SRV string.
- S3 permissions: Least-privilege (put/get on the bucket/prefix).
- Health flapping: Don't use /deep for k8s probes.
- High costs: Check the new org usage tab + rate limits. Rotate the key with a tighter cap.
- Stuck executions: Look at the reconciler logs + manual "kill" via UI or API.

---

## References

- `analysis-2.0/05-implementation-roadmap.md` (W2-1 table + dep graph)
- `analysis-2.0/06-pre-launch-gates.md` (Gate C table + exit criteria + launch sequence)
- `analysis-2.0/08-operator-checklist.md` (secrets + network + verify steps)
- `SECURITY.md` (pre-deployment checklist, production email, rotation)
- `docker-compose.yml`, `Dockerfile.backend`, `Dockerfile.frontend`
- `backend/routes/system.py` (health endpoints + current webhook 501 placeholders)
- `backend/server.py` (startup hooks, chromium bootstrap)
- `backend/llm_usage.py` (now also used by the W2-3 tab)
- Current `.env.example`

**After you have a successful restore drill on your real infra, mark Gate C as passed for your deployment.**

This runbook + the operator checklist turns "we can deploy" into "we can deploy reliably and recover."

(End of W2-1 runbook. Update this file with your specific cloud provider commands, IPs, bucket names, etc. as you execute it.)
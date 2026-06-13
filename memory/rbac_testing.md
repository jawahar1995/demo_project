# Phase G-1 — RBAC verification recipe

## Scope shipped
1. `organizations` + `org_members` collections.
2. Idempotent migration (every user → personal org; every project → org_id).
3. `require_role` dependency + `resolve_project_for_user` (cross-org → 404).
4. httpOnly Secure SameSite=Lax session cookie + per-session CSRF.
5. Global CSRF middleware on cookie-auth mutating verbs.
6. `audit_logs` collection + `audit(...)` helper, TTL 365 days.
7. Personal API tokens (`gl_pat_<32 hex>` format, bcrypt-hashed,
   shown once, scoped, revocable).
8. CHANGELOG v1.47.

## Backend tests

```bash
cd /app/backend
python -m pytest tests/test_iter42_phaseG1_rbac.py -v
```

8 tests:
- migration_creates_default_org_and_is_idempotent
- cross_org_get_returns_404_not_project_body
- viewer_blocked_editor_allowed
- login_sets_httponly_cookie_and_returns_csrf
- cookie_auth_post_requires_csrf_header
- bearer_token_bypasses_csrf
- audit_log_writes_login_and_project_create_no_credentials
- personal_api_token_create_use_revoke_round_trip

## Live curl recipe

```bash
BACKEND=https://semantic-testing.preview.emergentagent.com

# 1) Login → cookie + csrf_token
curl -i -X POST $BACKEND/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"<email>","password":"<pwd>"}'
# Look for: Set-Cookie: greenlight_session=...; HttpOnly; Secure; SameSite=Lax
# Body: {"token":"...","csrf_token":"glcsrf_<jti>","user":{...}}

# 2) Cross-org probe → 404
curl -X GET $BACKEND/api/projects/<otherUsersProjectId> \
  -H "Authorization: Bearer <yourJWT>"
# → HTTP 404 {"detail":"Project not found"}  (existence does NOT leak)

# 3) Viewer blocked from execute
curl -X POST $BACKEND/api/projects/<id>/execute \
  -H "Authorization: Bearer <viewerJWT>" -H "Content-Type: application/json" -d '{}'
# → HTTP 403 {"detail":"Forbidden — requires editor role…"}

# 4) Cookie-auth POST without CSRF
curl -b cookies.txt -X POST $BACKEND/api/projects \
  -H "Content-Type: application/json" -d '{"name":"x","url":"x"}'
# → HTTP 403 {"detail":"Missing or invalid CSRF token"}

# 5) Personal API token round-trip
curl -X POST $BACKEND/api/me/api-tokens \
  -H "Authorization: Bearer <jwt>" -H "Content-Type: application/json" \
  -d '{"name":"ci","scopes":["read","write"]}'
# → returns full gl_pat_<32-hex> ONCE
curl -X POST $BACKEND/api/projects \
  -H "Authorization: Bearer gl_pat_..." -d '...'   # works (no CSRF needed)
curl -X DELETE $BACKEND/api/me/api-tokens/<id> -H "Authorization: Bearer <jwt>"
# After revoke: bearer call → HTTP 401 {"detail":"Invalid API token"}
```

## Migration dry-run

```bash
MIGRATE_DRY_RUN=true sudo supervisorctl restart backend
# Or programmatic:
python3 -c "
import asyncio, os, json
from dotenv import load_dotenv; load_dotenv()
from motor.motor_asyncio import AsyncIOMotorClient
from tenancy import run_phaseG1_migration, ensure_indexes
async def go():
    c = AsyncIOMotorClient(os.environ['MONGO_URL'])
    db = c[os.environ['DB_NAME']]
    await ensure_indexes(db)
    print(json.dumps(await run_phaseG1_migration(db, dry_run=True), indent=2))
asyncio.run(go())
"
```

## Mocked vs LIVE
- Backend RBAC + cookie + CSRF + audit + PAT: **LIVE** end-to-end.
- Migration is idempotent; safe to run repeatedly.
- Frontend: cookie-aware (`withCredentials: true`) + CSRF header
  injection on mutating verbs.

## Out of scope (Phase G-2)
- Google / GitHub OAuth, SAML 2.0
- Org settings UI page (member CRUD, role change, audit-log viewer)
- Org switcher in header / multi-org membership UX
- Email invitations
- Stripe billing

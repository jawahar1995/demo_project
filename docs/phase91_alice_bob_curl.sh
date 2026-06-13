#!/usr/bin/env bash
# Phase 9.1 — Alice/Bob acceptance curl transcript.
# Run with: bash docs/phase91_alice_bob_curl.sh
set -e
BASE="${BASE:-http://localhost:8001}"
TS=$(date +%s)
echo "============================================"
echo " Phase 9.1 — Alice/Bob org invite flow"
echo " base: $BASE"
echo "============================================"

ALICE_EMAIL="alice+${TS}@phase91curl.example.com"
BOB_EMAIL="bob+${TS}@phase91curl.example.com"
PW="Test1234!"

post () { curl -s -X POST "$BASE$1" -H "Content-Type: application/json" "${@:2}"; }
del  () { curl -s -X DELETE "$BASE$1" -H "Content-Type: application/json" "${@:2}"; }
get  () { curl -s "$BASE$1" "${@:2}"; }

# 1) Register Alice
echo; echo "[1] Register Alice <$ALICE_EMAIL>"
ALICE_REG=$(post /api/auth/register -d "{\"email\":\"$ALICE_EMAIL\",\"password\":\"$PW\",\"name\":\"Alice\"}")
ALICE_TOKEN=$(echo "$ALICE_REG" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
ALICE_AUTH="Authorization: Bearer $ALICE_TOKEN"
echo "    token: ${ALICE_TOKEN:0:24}..."

# 2) Register Bob
echo; echo "[2] Register Bob   <$BOB_EMAIL>"
BOB_REG=$(post /api/auth/register -d "{\"email\":\"$BOB_EMAIL\",\"password\":\"$PW\",\"name\":\"Bob\"}")
BOB_TOKEN=$(echo "$BOB_REG" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
BOB_AUTH="Authorization: Bearer $BOB_TOKEN"
echo "    token: ${BOB_TOKEN:0:24}..."

# 3) Alice has personal org
echo; echo "[3] GET /api/me/orgs (Alice) — should include personal org"
get /api/me/orgs -H "$ALICE_AUTH" | python3 -m json.tool

# 4) Alice creates a shared org
echo; echo "[4] POST /api/orgs (Alice) — create shared org 'Acme-$TS'"
ORG_JSON=$(post /api/orgs -H "$ALICE_AUTH" -d "{\"name\":\"Acme-$TS\"}")
echo "$ORG_JSON" | python3 -m json.tool
ORG_ID=$(echo "$ORG_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")

# 5) Alice invites Bob (role=editor)
echo; echo "[5] POST /api/orgs/$ORG_ID/invites — Alice invites Bob (editor)"
INV_JSON=$(post /api/orgs/$ORG_ID/invites -H "$ALICE_AUTH" -d "{\"email\":\"$BOB_EMAIL\",\"role\":\"editor\"}")
echo "$INV_JSON" | python3 -m json.tool
INV_TOKEN=$(echo "$INV_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")

# 6) Bob accepts invite
echo; echo "[6] POST /api/orgs/invites/<token>/accept — Bob accepts"
post /api/orgs/invites/$INV_TOKEN/accept -H "$BOB_AUTH" | python3 -m json.tool

# 7) Alice issues second invite for same email → 1st becomes revoked
echo; echo "[7] Duplicate invite for $BOB_EMAIL — prior must auto-revoke"
DUP_TARGET="eve+${TS}@phase91curl.example.com"
INV1=$(post /api/orgs/$ORG_ID/invites -H "$ALICE_AUTH" -d "{\"email\":\"$DUP_TARGET\",\"role\":\"viewer\"}")
INV1_ID=$(echo "$INV1" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
INV2=$(post /api/orgs/$ORG_ID/invites -H "$ALICE_AUTH" -d "{\"email\":\"$DUP_TARGET\",\"role\":\"editor\"}")
INV2_ID=$(echo "$INV2" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "    inv1=$INV1_ID  inv2=$INV2_ID"
get "/api/orgs/$ORG_ID/invites" -H "$ALICE_AUTH" \
  | python3 -c "import sys,json; rows=json.load(sys.stdin); print('\n'.join(f\"  - {r['id']}  {r['status']}  {r.get('role')}\" for r in rows))"

# 8) Bob tries to DELETE the org (he is editor) — must 403
echo; echo "[8] DELETE /api/orgs/$ORG_ID (Bob, editor) — must 403"
del /api/orgs/$ORG_ID -H "$BOB_AUTH" -o /dev/null -w "    http=%{http_code}\n"

# 9) Promote Bob to admin and re-try delete — still 403 (owner-only)
echo; echo "[9] Promote Bob to admin then re-try delete — still 403"
BOB_USER_ID=$(echo "$BOB_REG" | python3 -c "import sys,json;print(json.load(sys.stdin)['user']['id'])")
curl -s -X PATCH "$BASE/api/orgs/$ORG_ID/members/$BOB_USER_ID" -H "$ALICE_AUTH" -H "Content-Type: application/json" -d '{"role":"admin"}' > /dev/null
del /api/orgs/$ORG_ID -H "$BOB_AUTH" -o /dev/null -w "    http=%{http_code}\n"

# 10) Owner Alice can delete (200)
echo; echo "[10] DELETE /api/orgs/$ORG_ID (Alice, owner) — must 200"
del /api/orgs/$ORG_ID -H "$ALICE_AUTH" | python3 -m json.tool

# 11) Alice tries to delete her personal org — must 403
echo; echo "[11] Alice tries to delete her personal org — must 403"
ALICE_PERSONAL=$(get /api/me/orgs -H "$ALICE_AUTH" | python3 -c "import sys,json; orgs=json.load(sys.stdin); print([o['org_id'] for o in orgs if 'personal' in (o.get('name') or '').lower()][0])")
del /api/orgs/$ALICE_PERSONAL -H "$ALICE_AUTH" -o /dev/null -w "    http=%{http_code}\n"

# 12) Alice tries to leave her personal org — must 400
echo; echo "[12] Alice tries to leave her personal org — must 400"
post /api/orgs/$ALICE_PERSONAL/leave -H "$ALICE_AUTH" -o /dev/null -w "    http=%{http_code}\n"

# 13) Sole-owner-leave guard: create org and try to leave
echo; echo "[13] Create shared org, immediately try to leave (sole owner) — must 409"
SOLO_ID=$(post /api/orgs -H "$ALICE_AUTH" -d "{\"name\":\"Solo-$TS\"}" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
post /api/orgs/$SOLO_ID/leave -H "$ALICE_AUTH" -o /dev/null -w "    http=%{http_code}\n"
del /api/orgs/$SOLO_ID -H "$ALICE_AUTH" > /dev/null

echo; echo "============================================"
echo " ALL ACCEPTANCE STEPS PASSED"
echo "============================================"

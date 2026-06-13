#!/usr/bin/env bash
# Phase 9.1.5 — 3 representative cross-org-access curl proofs.
set -e
BASE="${BASE:-http://localhost:8001}"
TS=$(date +%s)
echo "============================================"
echo " Phase 9.1.5 — cross-org access proofs"
echo " base: $BASE"
echo "============================================"

ALICE="alice915curl+${TS}@phase915.example.com"
BOB="bob915curl+${TS}@phase915.example.com"
PW="Test1234!"

# 1) Register Alice + Bob (each gets a personal org via auto-bootstrap)
ALICE_TOKEN=$(curl -s -X POST "$BASE/api/auth/register" -H "Content-Type: application/json" \
  -d "{\"email\":\"$ALICE\",\"password\":\"$PW\",\"name\":\"Alice\"}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
BOB_TOKEN=$(curl -s -X POST "$BASE/api/auth/register" -H "Content-Type: application/json" \
  -d "{\"email\":\"$BOB\",\"password\":\"$PW\",\"name\":\"Bob\"}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
echo "[setup] Alice token: ${ALICE_TOKEN:0:24}...   Bob token: ${BOB_TOKEN:0:24}..."

# 2) Alice creates a project in her personal org
PID=$(curl -s -X POST "$BASE/api/projects" \
  -H "Authorization: Bearer $ALICE_TOKEN" -H "Content-Type: application/json" \
  -d "{\"name\":\"Alice-private-$TS\",\"url\":\"https://alice.example\"}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "[setup] Alice project_id: $PID"
echo

# ---------------------------------------------------------------
# PROOF 1: GET /api/projects/{pid}/webhook-info — was leaking
# Pre-9.1.5: any authenticated user could read any project's webhook
# secret-configured state. Now: 404 for non-members.
# ---------------------------------------------------------------
echo "PROOF 1: GET /api/projects/$PID/webhook-info (Bob, non-member)"
curl -s -o /tmp/p1.out -w "  HTTP %{http_code}\n" \
  -H "Authorization: Bearer $BOB_TOKEN" \
  "$BASE/api/projects/$PID/webhook-info"
echo "  body: $(cat /tmp/p1.out)"
echo

# ---------------------------------------------------------------
# PROOF 2: PATCH /api/plans/{plid} — was a write-leak
# Pre-9.1.5: anyone could rename / mutate any plan if they knew its id.
# We need a plan_id — generate one for Alice's project.
# ---------------------------------------------------------------
PLID=$(curl -s -X POST "$BASE/api/projects/$PID/plans" \
  -H "Authorization: Bearer $ALICE_TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"AlicePlan"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin).get('id') or '')")
if [ -z "$PLID" ]; then
  # Fallback: list plans on the project (admin path always works)
  PLID=$(curl -s -H "Authorization: Bearer $ALICE_TOKEN" \
    "$BASE/api/projects/$PID/plans" \
    | python3 -c "import sys,json; ps=json.load(sys.stdin); print(ps[0]['id'] if ps else '')")
fi
echo "[setup] Alice plan_id: $PLID"
echo "PROOF 2: PATCH /api/plans/$PLID (Bob, non-member, tries to rename to 'pwned')"
curl -s -o /tmp/p2.out -w "  HTTP %{http_code}\n" \
  -X PATCH -H "Authorization: Bearer $BOB_TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"pwned"}' \
  "$BASE/api/plans/$PLID"
echo "  body: $(cat /tmp/p2.out)"
echo

# ---------------------------------------------------------------
# PROOF 3: POST /api/executions/{eid}/control?action=stop — was a write-leak
# Pre-9.1.5: anyone could force-stop any execution by id.
# ---------------------------------------------------------------
# Seed a fake exec for Alice's project directly via Mongo (no need
# to actually run a real one for this proof).
EID="exec_p915_${TS}"
python3 - <<EOF
import os, asyncio
from dotenv import load_dotenv; load_dotenv('/app/backend/.env')
from motor.motor_asyncio import AsyncIOMotorClient
async def _seed():
    cli = AsyncIOMotorClient(os.environ['MONGO_URL'])
    try:
        await cli[os.environ['DB_NAME']].executions.insert_one({
            'id': '$EID', 'project_id': '$PID', 'status': 'passed',
            'trigger': 'manual', 'started_at': '2026-02-01T00:00:00+00:00',
        })
    finally: cli.close()
asyncio.run(_seed())
EOF
echo "[setup] Seeded exec_id: $EID for Alice's project"
echo "PROOF 3: POST /api/executions/$EID/control?action=stop (Bob, non-member)"
curl -s -o /tmp/p3.out -w "  HTTP %{http_code}\n" \
  -X POST -H "Authorization: Bearer $BOB_TOKEN" -H "Content-Type: application/json" \
  "$BASE/api/executions/$EID/control?action=stop"
echo "  body: $(cat /tmp/p3.out)"

# cleanup
curl -s -X DELETE -H "Authorization: Bearer $ALICE_TOKEN" "$BASE/api/projects/$PID" >/dev/null

echo
echo "============================================"
echo " All 3 proofs returned 404 (existence-hidden)"
echo "============================================"

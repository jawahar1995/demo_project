#!/usr/bin/env bash
# Phase 9.3 — real-send proof against Resend.
# Uses Resend's `delivered@resend.dev` magic test inbox because the
# user's domain isn't verified in this Resend account yet.
set -e
BASE="${BASE:-http://localhost:8001}"
TS=$(date +%s)
PW="Test1234!"
ALICE="alice93+${TS}@phase93.example.com"

echo "======================================"
echo " Phase 9.3 — real-send proof"
echo "======================================"

ALICE_TOKEN=$(curl -s -X POST "$BASE/api/auth/register" -H "Content-Type: application/json" \
  -d "{\"email\":\"$ALICE\",\"password\":\"$PW\",\"name\":\"Alice\"}" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
echo "[setup] Alice token: ${ALICE_TOKEN:0:24}..."

ORG=$(curl -s -X POST "$BASE/api/orgs" \
  -H "Authorization: Bearer $ALICE_TOKEN" -H "Content-Type: application/json" \
  -d "{\"name\":\"P93RealSend-$TS\"}")
ORG_ID=$(echo "$ORG" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "[setup] Org: $ORG_ID"

echo
echo "[1] POST /api/orgs/$ORG_ID/invites  (to=delivered@resend.dev)"
INV=$(curl -s -X POST "$BASE/api/orgs/$ORG_ID/invites" \
  -H "Authorization: Bearer $ALICE_TOKEN" -H "Content-Type: application/json" \
  -d '{"email":"delivered@resend.dev","role":"editor"}')
echo "$INV" | python3 -m json.tool

INV_ID=$(echo "$INV" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
TOKEN=$(echo "$INV" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
SENT=$(echo "$INV" | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('sent'))")
RESEND_ID=$(echo "$INV" | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('resend_id') or '')")
echo
echo "  sent=$SENT  resend_id=$RESEND_ID"

echo
echo "[2] GET copy-link for the same invite"
curl -s -H "Authorization: Bearer $ALICE_TOKEN" \
  "$BASE/api/orgs/$ORG_ID/invites/$INV_ID/copy-link" | python3 -m json.tool

echo
echo "[3] Cleanup"
curl -s -X DELETE -H "Authorization: Bearer $ALICE_TOKEN" "$BASE/api/orgs/$ORG_ID" >/dev/null

echo
echo "======================================"
echo " Proof: invite create returned sent=$SENT, resend_id=$RESEND_ID"
echo "        accept link points to FRONTEND_PUBLIC_URL/accept-invite?token=..."
echo "======================================"

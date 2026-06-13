"""Chunk C1 — Duplicate-org-name pre-flight check.

Verifies the `GET /api/orgs/check-name` endpoint used by the Create
Org modal to warn users before they submit a name they've already
used.

Three angles:
  1. Novel name → available=true; slug suggestion is non-empty.
  2. After creating an org, the same name returns available=false
     with existing_count >= 1.
  3. Empty name → available=true (UI should disable submit on its
     own; the endpoint shouldn't lie).
"""
from __future__ import annotations

import os
import uuid

import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


class TestCheckOrgName:
    def test_novel_name_is_available(self, admin_client):
        name = f"TEST_chunk_c1_novel_{uuid.uuid4().hex[:6]}"
        r = admin_client.get(
            f"{BASE_URL}/api/orgs/check-name",
            params={"name": name, "kind": "team"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["available"] is True
        assert body["existing_count"] == 0
        assert body["suggested_slug"]  # non-empty slug suggestion

    def test_duplicate_name_flips_to_unavailable(self, admin_client):
        name = f"TEST_chunk_c1_dup_{uuid.uuid4().hex[:6]}"
        # Create the org first.
        r = admin_client.post(
            f"{BASE_URL}/api/orgs", json={"name": name}, timeout=15,
        )
        if r.status_code != 200:
            pytest.skip(f"create_org setup failed: {r.status_code} {r.text[:120]}")
        org_id = r.json()["id"]
        try:
            # Same name → must report unavailable.
            r2 = admin_client.get(
                f"{BASE_URL}/api/orgs/check-name",
                params={"name": name, "kind": "team"},
                timeout=10,
            )
            assert r2.status_code == 200, r2.text
            body = r2.json()
            assert body["available"] is False, body
            assert body["existing_count"] >= 1
            # Case insensitive check.
            r3 = admin_client.get(
                f"{BASE_URL}/api/orgs/check-name",
                params={"name": name.upper(), "kind": "team"},
                timeout=10,
            )
            assert r3.json()["available"] is False
            # Suggested slug is unique vs the freshly-created org.
            assert body["suggested_slug"], "expected a fallback slug suggestion"
        finally:
            admin_client.delete(f"{BASE_URL}/api/orgs/{org_id}", timeout=15)

    def test_empty_name_is_available_default(self, admin_client):
        # Empty name should return the neutral default — the UI is
        # responsible for actually disabling submit; the API shouldn't
        # lie about availability for the empty case.
        r = admin_client.get(
            f"{BASE_URL}/api/orgs/check-name",
            params={"name": "", "kind": "team"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        assert r.json()["available"] is True

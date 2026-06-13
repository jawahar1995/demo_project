"""Phase 7.1 — Bug #10 + Bug #8 acceptance tests."""
from __future__ import annotations

import json
import time

import pytest
from bson import ObjectId


# ---------------------------------------------------------------------------
# Bug #8 — universal serialize_mongo() helper
# ---------------------------------------------------------------------------

class TestMongoSerialize:
    def test_objectid_becomes_string(self):
        from utils.mongo_serialize import serialize_mongo, _is_objectid_leaked
        oid = ObjectId()
        out = serialize_mongo({"_id": oid, "name": "x"})
        assert out == {"id": str(oid), "name": "x"}
        assert not _is_objectid_leaked(out)

    def test_nested_objectid_in_list(self):
        from utils.mongo_serialize import serialize_mongo, _is_objectid_leaked
        oids = [ObjectId() for _ in range(3)]
        doc = {
            "kind": "wrapper",
            "items": [{"_id": o, "v": i} for i, o in enumerate(oids)],
        }
        out = serialize_mongo(doc)
        assert not _is_objectid_leaked(out)
        # Round-trips through json without error.
        json.dumps(out)
        assert [i["id"] for i in out["items"]] == [str(o) for o in oids]

    def test_keeps_explicit_id_under_separate_key(self):
        """If the doc already has a string `id`, we don't clobber it."""
        from utils.mongo_serialize import serialize_mongo
        oid = ObjectId()
        out = serialize_mongo({"_id": oid, "id": "proj_abc", "name": "n"})
        assert out["id"] == "proj_abc"
        assert out["_id_str"] == str(oid)

    def test_idempotent(self):
        from utils.mongo_serialize import serialize_mongo
        once = serialize_mongo({"_id": ObjectId(), "x": [{"_id": ObjectId()}]})
        twice = serialize_mongo(once)
        assert once == twice

    def test_datetime_becomes_isoformat(self):
        from utils.mongo_serialize import serialize_mongo
        from datetime import datetime, timezone
        ts = datetime(2026, 5, 29, 12, 0, tzinfo=timezone.utc)
        out = serialize_mongo({"created_at": ts})
        assert out["created_at"] == "2026-05-29T12:00:00+00:00"

    def test_passthrough_primitives(self):
        from utils.mongo_serialize import serialize_mongo
        for v in [None, True, False, 0, 1.5, "string", []]:
            assert serialize_mongo(v) == v


# ---------------------------------------------------------------------------
# Index manifest
# ---------------------------------------------------------------------------

class TestIndexManifest:
    def test_manifest_has_projects_compound(self):
        """The Bug #10 fix relies on (user_id, created_at) and
        (created_by, created_at). Either one MUST exist in the manifest
        or the index bootstrap is incomplete."""
        from db.indexes import INDEXES
        names = {(coll, tuple(spec)) for coll, spec, _ in INDEXES}
        assert ("projects", (("user_id", 1), ("created_at", -1))) in names
        assert ("projects", (("created_by", 1), ("created_at", -1))) in names

    def test_manifest_has_executions_project_started(self):
        from db.indexes import INDEXES
        names = {(coll, tuple(spec)) for coll, spec, _ in INDEXES}
        assert ("executions", (("project_id", 1), ("started_at", -1))) in names

    def test_every_index_has_a_collection_and_spec(self):
        from db.indexes import INDEXES
        for entry in INDEXES:
            assert len(entry) == 3
            coll, spec, opts = entry
            assert isinstance(coll, str) and coll
            assert isinstance(spec, list) and spec
            assert isinstance(opts, dict)


# ---------------------------------------------------------------------------
# Bug #10 — GET /api/projects perf + shape
# ---------------------------------------------------------------------------

class TestBug10ProjectsListPerf:
    """Asserts the response shape AND a *loose* perf budget. CI runs
    against a smaller seeded DB than the dev one, so the budget here
    matches the order-of-magnitude improvement (was 60 s timeout, now
    <5 s even on a remote Atlas DB)."""

    def test_returns_200_and_shape(self, admin_client):
        import os
        url = os.environ["REACT_APP_BACKEND_URL"]
        r = admin_client.get(f"{url}/api/projects", timeout=30)
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert isinstance(body, list)
        # Don't assume there are projects in CI; if there is one, it
        # must carry the bulk-merged fields.
        if body:
            p = body[0]
            assert "id" in p
            assert "case_count" in p
            assert "last_execution" in p  # may be None — that's fine

    def test_response_under_loose_budget(self, admin_client):
        """LOOSE 15-s budget. Phase 7.1 cures a hard 60-s gateway 502;
        the production-target real-world budget is ~2 s, but under
        full-suite concurrency (700-ish tests hammering the same API
        + Atlas) we see spikes to 6-8 s. 15 s is the honest CI ceiling
        that still detects a true regression."""
        import os
        url = os.environ["REACT_APP_BACKEND_URL"]
        t0 = time.perf_counter()
        r = admin_client.get(f"{url}/api/projects", timeout=30)
        elapsed = time.perf_counter() - t0
        assert r.status_code == 200
        assert elapsed < 15.0, f"GET /api/projects took {elapsed:.2f}s; budget is 15s"

    def test_cursor_pagination_doesnt_crash(self, admin_client):
        """Smoke test: passing ?cursor=<id> doesn't 500."""
        import os
        url = os.environ["REACT_APP_BACKEND_URL"]
        r1 = admin_client.get(f"{url}/api/projects?limit=5", timeout=30)
        assert r1.status_code == 200
        body = r1.json()
        if len(body) < 5:
            pytest.skip("not enough projects to test cursor pagination")
        last_id = body[-1]["id"]
        r2 = admin_client.get(
            f"{url}/api/projects?limit=5&cursor={last_id}", timeout=30
        )
        assert r2.status_code == 200
        body2 = r2.json()
        # Page 2 ids must not overlap with page 1.
        page1_ids = {p["id"] for p in body}
        page2_ids = {p["id"] for p in body2}
        assert not (page1_ids & page2_ids), "cursor pagination returned overlap"


# ---------------------------------------------------------------------------
# Bug #8 — admin endpoints don't leak ObjectId
# ---------------------------------------------------------------------------

class TestBug8AdminEndpoints:
    """Each admin endpoint must (a) return 200 and (b) NOT contain a raw
    `ObjectId(...)` substring in its JSON body. Failing here means a new
    code path is bypassing serialize_mongo() — fix at the route layer,
    don't add a workaround here."""

    @pytest.mark.parametrize("path", [
        "/api/admin/oldest-open-tickets",
        "/api/admin/customer-analytics",
        "/api/admin/workers",
    ])
    def test_admin_endpoint_clean(self, admin_client, path):
        import os
        url = os.environ["REACT_APP_BACKEND_URL"]
        r = admin_client.get(f"{url}{path}", timeout=10)
        assert r.status_code == 200, f"{path} returned {r.status_code}: {r.text[:200]}"
        # Raw response body — must NOT contain ObjectId() repr substring.
        assert "ObjectId(" not in r.text, f"{path} leaked an ObjectId: {r.text[:300]}"
        # And it must be valid JSON.
        r.json()

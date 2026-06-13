"""Universal Mongo-to-JSON serialization helper (Phase 7.1 — Bug #8 fix).

A handful of admin endpoints leak raw Mongo `ObjectId` values into
responses, which FastAPI's `jsonable_encoder` then 500s on with::

    ValueError: [TypeError("'ObjectId' object is not iterable")]

The two clean ways to prevent this:

  (a) Project `{"_id": 0}` on every `find()` call. Brittle — easy to miss
      a new route; loses the id field; downstream callers that read
      ``_id`` break.

  (b) Walk the document at the route boundary, replace every
      ``ObjectId`` with ``str(ObjectId)``, and rename ``_id`` to ``id``.

We pick (b). It's defensive, idempotent, and adds ~µs of overhead per
response — well under any practical p99 budget.

Usage::

    from utils.mongo_serialize import serialize_mongo

    @router.get("/widgets")
    async def list_widgets():
        rows = await db.widgets.find({}).to_list(100)
        return serialize_mongo(rows)
"""
from __future__ import annotations

from datetime import datetime, date
from typing import Any

from bson import ObjectId


__all__ = ["serialize_mongo", "_is_objectid_leaked"]


def serialize_mongo(obj: Any) -> Any:
    """Recursively walk ``obj`` and return a JSON-safe equivalent.

    - ``ObjectId`` instances become ``str(ObjectId)``.
    - The key ``"_id"`` is renamed to ``"id"`` on every dict it appears
      on, but only if the dict doesn't already carry an ``"id"`` key
      (callers that have a separate string ``id`` keep both: their
      explicit ``id`` field and a stringified ``_id`` under the new
      ``"_id_str"`` key — though in practice this branch is rare and
      most documents only have one or the other).
    - ``datetime`` / ``date`` get ``.isoformat()``'d. Mongo stores
      naive datetimes; we don't try to fix the tz here.
    - Everything else is passed through.

    Idempotent: calling ``serialize_mongo`` on an already-serialized
    payload is a no-op.
    """
    # Fast path: primitives.
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, ObjectId):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        out: dict = {}
        for k, v in obj.items():
            if k == "_id":
                sv = serialize_mongo(v)
                if "id" in obj:
                    # Caller has its own `id` (the common Greenlight
                    # convention — uuid-prefixed strings). Surface the
                    # stringified Mongo `_id` under a distinct key so we
                    # don't clobber.
                    out["_id_str"] = sv
                else:
                    out["id"] = sv
            else:
                out[k] = serialize_mongo(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [serialize_mongo(x) for x in obj]
    if isinstance(obj, set):
        return [serialize_mongo(x) for x in sorted(obj, key=str)]
    # Bytes — fall through to str() so we don't blow up on rare
    # binary data left over from legacy fields.
    if isinstance(obj, (bytes, bytearray)):
        try:
            return obj.decode("utf-8")
        except UnicodeDecodeError:
            return obj.hex()
    # Last-resort: defer to default jsonable_encoder by returning as-is.
    return obj


def _is_objectid_leaked(payload: Any) -> bool:
    """Test helper: walk ``payload`` and return True iff a raw
    ``ObjectId`` is still present. Used by unit tests to assert the
    serializer caught everything."""
    if isinstance(payload, ObjectId):
        return True
    if isinstance(payload, dict):
        return any(_is_objectid_leaked(v) for v in payload.values())
    if isinstance(payload, (list, tuple, set)):
        return any(_is_objectid_leaked(v) for v in payload)
    return False

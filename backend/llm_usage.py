"""LLM token-usage ledger.

Every LLM call logs one row to `db.llm_usage` so the UI can show how many
tokens (and roughly how much money) each project / plan / case / execution
has consumed. That lets users decide whether daily regressions are worth
the spend vs. weekly.

Rows look like:
{
  id, created_at,
  project_id, plan_id, case_id, execution_id, op,
  provider, model,
  prompt_tokens, completion_tokens, total_tokens,
  cost_usd  (best-effort estimate)
}
"""
from typing import Dict, Any, Optional
from datetime import datetime, timezone
import uuid


# Rough per-model pricing (USD per 1M tokens) — last known public prices.
# Small inaccuracies are fine; this is a cost HINT for users, not a billing
# system. Fallback is a neutral median cost.
_PRICES_PER_M: Dict[str, Dict[str, float]] = {
    "anthropic/claude-3.5-sonnet": {"prompt": 3.0, "completion": 15.0},
    "anthropic/claude-3.7-sonnet": {"prompt": 3.0, "completion": 15.0},
    "anthropic/claude-sonnet-4": {"prompt": 3.0, "completion": 15.0},
    "claude-sonnet-4-5-20250929": {"prompt": 3.0, "completion": 15.0},
    "openai/gpt-4o": {"prompt": 2.5, "completion": 10.0},
    "openai/gpt-4o-mini": {"prompt": 0.15, "completion": 0.60},
    "openai/gpt-4.1": {"prompt": 5.0, "completion": 15.0},
    "google/gemini-2.0-flash-001": {"prompt": 0.10, "completion": 0.40},
    "google/gemini-2.5-pro": {"prompt": 1.25, "completion": 5.0},
    "deepseek/deepseek-chat": {"prompt": 0.14, "completion": 0.28},
}
_DEFAULT_PRICE = {"prompt": 2.0, "completion": 8.0}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    p = _PRICES_PER_M.get(model) or _PRICES_PER_M.get(model.lower()) or _DEFAULT_PRICE
    return round(
        (prompt_tokens * p["prompt"] + completion_tokens * p["completion"]) / 1_000_000,
        6,
    )


async def log_llm_usage(
    db,
    *,
    project_id: Optional[str] = None,
    plan_id: Optional[str] = None,
    case_id: Optional[str] = None,
    execution_id: Optional[str] = None,
    op: str = "unknown",
    provider: str = "",
    model: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    **extra_tags: Any,
) -> Dict[str, Any]:
    """Insert one row into the usage ledger.

    `extra_tags` accepts arbitrary keyword arguments (e.g. `area`,
    `module`, `group`) so callers can break spend down by any
    dimension they like without us having to hard-code every column.
    The values are dropped onto the row verbatim under the matching
    key — Mongo handles schema-less docs natively, the analytics
    endpoints already filter / group by op + project_id and ignore
    keys they don't know.

    Defensive: never raises. Usage logging must not break the
    underlying LLM call.
    """
    total = prompt_tokens + completion_tokens
    cost = estimate_cost_usd(model, prompt_tokens, completion_tokens)
    row = {
        "id": "llm_" + uuid.uuid4().hex[:16],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "project_id": project_id,
        "plan_id": plan_id,
        "case_id": case_id,
        "execution_id": execution_id,
        "op": op,
        "provider": provider,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total,
        "cost_usd": cost,
    }
    # Stamp any caller-supplied tags. Coerce non-primitive values to
    # str so we never try to BSON-encode something exotic.
    for k, v in (extra_tags or {}).items():
        if not k or k in row:
            continue  # don't let extra tags clobber canonical columns
        if isinstance(v, (str, int, float, bool, type(None))):
            row[k] = v
        else:
            row[k] = str(v)[:200]
    try:
        await db.llm_usage.insert_one(dict(row))
    except Exception:
        pass
    row.pop("_id", None)
    return row


# --- Aggregation helper for org/project usage views (W2-3) ---

from typing import Any, Dict, List, Optional


async def aggregate_llm_usage(
    db,
    *,
    project_ids: Optional[List[str]] = None,
    days: int = 30,
) -> Dict[str, Any]:
    """Return aggregated LLM usage suitable for UI cards and org tabs.

    Compatible with existing project_llm_usage response shape (plus by_project for org use).
    """
    from datetime import timedelta, datetime, timezone

    since = (datetime.now(timezone.utc) - timedelta(days=max(1, days))).isoformat()
    query: Dict[str, Any] = {}
    if project_ids:
        query["project_id"] = {"$in": [pid for pid in project_ids if pid]}

    if not query and not project_ids:
        # no filter -> empty (caller should pass explicit scope for org)
        return _empty_llm_usage(days)

    rows = await db.llm_usage.find(
        {**query, "created_at": {"$gte": since}},
        {"_id": 0},
    ).to_list(50000)

    totals = {"prompt": 0, "completion": 0, "total": 0, "cost_usd": 0.0, "calls": 0}
    by_op: Dict[str, Dict[str, Any]] = {}
    by_model: Dict[str, Dict[str, Any]] = {}
    by_project: Dict[str, Dict[str, Any]] = {}
    by_execution: Dict[str, Dict[str, Any]] = {}
    by_case: Dict[str, Dict[str, Any]] = {}

    def _bump(bucket: dict, r: dict):
        bucket["prompt"] = bucket.get("prompt", 0) + (r.get("prompt_tokens") or 0)
        bucket["completion"] = bucket.get("completion", 0) + (r.get("completion_tokens") or 0)
        bucket["total"] = bucket.get("total", 0) + (r.get("total_tokens") or 0)
        bucket["cost_usd"] = round(bucket.get("cost_usd", 0.0) + (r.get("cost_usd") or 0.0), 6)
        bucket["calls"] = bucket.get("calls", 0) + 1

    for r in rows:
        _bump(totals, r)
        _bump(by_op.setdefault(r.get("op") or "unknown", {}), r)
        _bump(by_model.setdefault(r.get("model") or "?", {}), r)
        pid = r.get("project_id")
        if pid:
            _bump(by_project.setdefault(pid, {}), r)
        eid = r.get("execution_id")
        if eid:
            _bump(by_execution.setdefault(eid, {}), r)
        cid = r.get("case_id")
        if cid:
            _bump(by_case.setdefault(cid, {}), r)

    def _top(d: dict, n: int = 10):
        items = [{"key": k, **v} for k, v in d.items()]
        items.sort(key=lambda x: -x.get("cost_usd", 0))
        return items[:n]

    return {
        "window_days": days,
        "totals": totals,
        "by_op": [{"op": k, **v} for k, v in by_op.items()],
        "by_model": [{"model": k, **v} for k, v in by_model.items()],
        "by_project": [{"project_id": k, **v} for k, v in by_project.items()],
        "top_cases": _top(by_case, 10),
        "top_executions": _top(by_execution, 10),
    }


def _empty_llm_usage(days: int) -> Dict[str, Any]:
    z = {"prompt": 0, "completion": 0, "total": 0, "cost_usd": 0.0, "calls": 0}
    return {
        "window_days": days,
        "totals": z,
        "by_op": [],
        "by_model": [],
        "by_project": [],
        "top_executions": [],
    }

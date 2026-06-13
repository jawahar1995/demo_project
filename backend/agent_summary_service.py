"""Post-execution agent summary — plain-language release readout."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("greenlight.agent_summary")

AGENT_SUMMARY_SYSTEM = """You are Greenlight's QA agent. Summarize a finished test execution
for a developer or QA lead. Be concise, actionable, and honest.

Return ONLY valid JSON:
{
  "headline": "one sentence overall result",
  "bullets": ["3-5 bullets: what happened, max 120 chars each"],
  "top_failure": "single most important failure to fix first, or null if all passed",
  "release_ready": true|false,
  "confidence": "high"|"medium"|"low"
}

Do not invent failures not present in the input. Prefer root-cause language over stack traces."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _collect_execution_facts(db, execution_id: str) -> Optional[Dict[str, Any]]:
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        return None
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0},
    ).to_list(500)
    failures: List[dict] = []
    for r in runs:
        if r.get("status") != "failed":
            continue
        for sr in (r.get("step_results") or [])[-8:]:
            if sr.get("status") == "failed":
                failures.append({
                    "case": r.get("case_name"),
                    "step": sr.get("index"),
                    "action": sr.get("action"),
                    "error": (sr.get("error") or "")[:200],
                    "visual_diff": bool(sr.get("visual_diff")),
                })
                if len(failures) >= 12:
                    break
        if len(failures) >= 12:
            break

    summary = e.get("summary") or {}
    return {
        "execution_id": execution_id,
        "project_id": e.get("project_id"),
        "status": e.get("status"),
        "passed": summary.get("passed", e.get("passed", 0)),
        "failed": summary.get("failed", e.get("failed", 0)),
        "skipped": summary.get("skipped", 0),
        "healed": summary.get("healed", 0),
        "failures_sample": failures,
    }


async def generate_execution_agent_summary(
    db,
    execution_id: str,
    *,
    force: bool = False,
) -> Optional[Dict[str, Any]]:
    """Generate and persist agent_summary on the execution doc."""
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        return None
    if e.get("agent_summary") and not force:
        return e["agent_summary"]
    if e.get("status") not in ("passed", "failed", "stopped"):
        return None

    facts = await _collect_execution_facts(db, execution_id)
    if not facts:
        return None

    import json
    from llm_service import llm_complete, extract_json, AIUnavailable

    user_prompt = json.dumps(facts, indent=2, default=str)[:12000]
    try:
        raw = await llm_complete(
            db,
            AGENT_SUMMARY_SYSTEM,
            user_prompt,
            json_mode=True,
            usage_tags={
                "feature": "agent_execution_summary",
                "execution_id": execution_id,
                "project_id": facts.get("project_id"),
            },
        )
        parsed = extract_json(raw) or {}
    except AIUnavailable as exc:
        doc = {
            "generated_at": _now_iso(),
            "error": exc.to_dict(),
            "headline": "Agent summary unavailable — configure OpenRouter in Settings.",
            "bullets": [],
            "release_ready": None,
        }
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {"agent_summary": doc, "agent_summary_status": "error"}},
        )
        return doc
    except Exception as exc:
        logger.exception("agent summary failed for %s", execution_id)
        return None

    doc = {
        "generated_at": _now_iso(),
        "headline": (parsed.get("headline") or "").strip()[:280],
        "bullets": [str(b)[:200] for b in (parsed.get("bullets") or [])[:6]],
        "top_failure": parsed.get("top_failure"),
        "release_ready": parsed.get("release_ready"),
        "confidence": parsed.get("confidence") or "medium",
    }
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"agent_summary": doc, "agent_summary_status": "ready"}},
    )
    return doc


def schedule_execution_agent_summary(db, execution_id: str) -> None:
    """Fire-and-forget after execution completes."""

    async def _run():
        try:
            await generate_execution_agent_summary(db, execution_id)
        except Exception:
            logger.exception("background agent summary failed for %s", execution_id)

    try:
        asyncio.get_running_loop().create_task(_run())
    except RuntimeError:
        pass
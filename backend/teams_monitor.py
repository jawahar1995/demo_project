"""Microsoft Teams Channel Monitor Daemon.

Ingests Teams messages (real or mock), extracts feature/bug requirements,
automatically generates test cases (positive, negative, edge, regression),
executes the tests, and reports the results.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from utils.helpers import new_id, now_iso

logger = logging.getLogger("greenlight.teams_monitor")

TEAMS_EXTRACT_SYSTEM_PROMPT = """You are an AI QA Engineer for Greenlight.
Analyze the following Microsoft Teams channel message or discussion thread.
1. Determine if it contains a feature request, bug report, or code change description.
2. If it is NOT a feature request, bug report, or code change description, set "is_actionable" to false in the output JSON.
3. If it is actionable, extract the requirements and convert them into structured test cases.
4. Generate detailed test cases covering all of these scenario types:
   - positive (happy path scenarios verifying correct behavior)
   - negative (error handling, invalid input scenarios)
   - edge (boundary conditions, limits, or special inputs)
   - regression (key functionality that must not break due to this change)
5. Format each test case with clear, sequential steps (with action and expected result).

You MUST return ONLY valid JSON in this exact structure:
{
  "is_actionable": true,
  "type": "feature_request" | "bug_report" | "change_description",
  "requirements_summary": "Clear summary of the requirements...",
  "test_cases": [
    {
      "name": "Descriptive test case name",
      "description": "Brief description of the test scenario",
      "priority": "high" | "medium" | "low",
      "scenario_type": "positive" | "negative" | "edge" | "regression",
      "steps": [
        {
          "action": "Step action to perform",
          "expected": "Expected result of this step"
        }
      ]
    }
  ]
}
"""

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_teams_messages(db, project: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Fetch messages from Microsoft Teams.
    
    If Microsoft Graph API client credentials are set, fetches from Graph API.
    Otherwise, falls back to Mock Mode and queries the teams_mock_messages collection.
    """
    cfg = (project.get("integrations") or {}).get("teams_monitor") or {}
    tenant_id = cfg.get("tenant_id")
    client_id = cfg.get("client_id")
    client_secret = ""
    
    if cfg.get("encrypted_client_secret"):
        try:
            from crypto_service import decrypt_secret
            client_secret = decrypt_secret(cfg["encrypted_client_secret"])
        except Exception:
            pass
            
    team_id = cfg.get("team_id")
    channel_id = cfg.get("channel_id")
    
    if tenant_id and client_id and client_secret and team_id and channel_id:
        # Real Mode: Connect to Microsoft Graph API
        import httpx
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # 1. Fetch access token
                token_res = await client.post(
                    f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "scope": "https://graph.microsoft.com/.default",
                    }
                )
                if token_res.status_code != 200:
                    logger.error("Teams Monitor: Failed to fetch access token: %s", token_res.text)
                    return []
                token = token_res.json().get("access_token")
                
                # 2. Fetch channel messages
                msg_res = await client.get(
                    f"https://graph.microsoft.com/v1.0/teams/{team_id}/channels/{channel_id}/messages",
                    headers={"Authorization": f"Bearer {token}"}
                )
                if msg_res.status_code != 200:
                    logger.error("Teams Monitor: Failed to fetch channel messages: %s", msg_res.text)
                    return []
                
                messages = []
                for m in msg_res.json().get("value", []):
                    content = m.get("body", {}).get("content", "")
                    # strip HTML tags if present in Teams message body
                    import re
                    content_clean = re.sub(r"<[^>]+>", " ", content)
                    messages.append({
                        "message_id": m.get("id"),
                        "thread_id": m.get("conversationId") or m.get("id"),
                        "content": content_clean.strip(),
                        "author": m.get("from", {}).get("user", {}).get("displayName", "User"),
                        "created_at": m.get("createdDateTime") or _now_iso()
                    })
                return messages
        except Exception:
            logger.exception("Teams Monitor: Error during Graph API retrieval")
            return []
            
    else:
        # Mock Mode: Query teams_mock_messages collection
        mock_messages = await db.teams_mock_messages.find(
            {"project_id": project["id"]}
        ).to_list(100)
        
        # Pre-seed mock messages if completely empty on first check
        if not mock_messages:
            seed_msgs = [
                {
                    "id": "msg_mock_feature_123",
                    "message_id": "msg_mock_feature_123",
                    "thread_id": "thread_mock_feature_123",
                    "project_id": project["id"],
                    "content": "Hey team, we need to implement a new 'Export to CSV' button in the dashboard settings page. It should allow downloading all project settings as a CSV file. It must validate that only administrators can perform this action, and handle any network timeout gracefully.",
                    "author": "Product Manager",
                    "created_at": _now_iso()
                },
                {
                    "id": "msg_mock_bug_456",
                    "message_id": "msg_mock_bug_456",
                    "thread_id": "thread_mock_bug_456",
                    "project_id": project["id"],
                    "content": "Hi QA! The checkout page is crashing when checking out with an expired credit card. It should show a friendly error message 'Card Expired' instead of a white screen. Let's make sure we test invalid and expired cards.",
                    "author": "Support Team Lead",
                    "created_at": _now_iso()
                }
            ]
            for s in seed_msgs:
                await db.teams_mock_messages.insert_one(s)
            mock_messages = seed_msgs
            
        return mock_messages


async def process_single_message(db, project: Dict[str, Any], message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process a single Teams message: classify, extract requirements, build test plan, execute, and report."""
    project_id = project["id"]
    message_id = message["message_id"]
    
    # 1. Double check duplicate prevention
    existing = await db.teams_integration_runs.find_one({
        "project_id": project_id,
        "message_id": message_id
    })
    if existing:
        return existing
        
    logger.info("Teams Monitor: Processing message %s from thread %s", message_id, message.get("thread_id"))
    
    # 2. Call LLM to classify and extract structured test cases
    from llm_service import llm_complete, extract_json, AIUnavailable
    user_prompt = f"Project: {project.get('name')}\nDescription: {project.get('description')}\nTeams Message Content:\n{message.get('content')}"
    
    try:
        raw_llm = await llm_complete(
            db,
            TEAMS_EXTRACT_SYSTEM_PROMPT,
            user_prompt,
            json_mode=True,
            usage_tags={"feature": "teams_monitor_extraction", "project_id": project_id}
        )
        parsed = extract_json(raw_llm) or {}
    except Exception as e:
        logger.error("Teams Monitor: LLM call failed: %s", e)
        return None
        
    if not parsed.get("is_actionable"):
        logger.info("Teams Monitor: Message %s classified as non-actionable", message_id)
        # Record as processed but skipped
        record = {
            "id": f"teams_run_{uuid.uuid4().hex[:12]}",
            "project_id": project_id,
            "message_id": message_id,
            "thread_id": message.get("thread_id"),
            "content": message.get("content"),
            "status": "skipped",
            "reason": "Not actionable QA requirement",
            "created_at": now_iso(),
            "updated_at": now_iso()
        }
        await db.teams_integration_runs.insert_one(record)
        return record
        
    req_summary = parsed.get("requirements_summary") or "Teams Extracted Requirements"
    msg_type = parsed.get("type") or "feature_request"
    cases_data = parsed.get("test_cases") or []
    
    # 3. Automatically generate a Test Plan based on the identified changes
    plan_id = new_id("plan_teams_")
    
    # Convert cases into database structure
    formatted_cases = []
    for c in cases_data:
        steps = []
        for idx, s in enumerate(c.get("steps") or []):
            steps.append({
                "index": idx,
                "action": s.get("action") or "Action",
                "description": s.get("expected") or "Expected outcome"
            })
        formatted_cases.append({
            "id": new_id("case_"),
            "name": c.get("name") or "Extracted Test Case",
            "description": c.get("description") or "",
            "priority": c.get("priority") or "medium",
            "scenario_type": c.get("scenario_type") or "positive",
            "steps": steps,
            "tags": ["teams-extracted", msg_type, c.get("scenario_type", "positive")]
        })
        
    plan_doc = {
        "id": plan_id,
        "project_id": project_id,
        "name": f"Teams Plan: {req_summary[:50]}...",
        "description": f"Generated from Teams thread {message.get('thread_id')}. Original text: \"{message.get('content')[:140]}...\"",
        "modules": [
            {
                "id": new_id("mod_"),
                "name": f"Teams: {msg_type.replace('_', ' ').capitalize()}",
                "description": req_summary,
                "groups": [
                    {
                        "id": new_id("grp_"),
                        "name": "Scenarios",
                        "description": "Scenarios extracted by AI",
                        "cases": formatted_cases
                    }
                ]
            }
        ],
        "ai_generated": True,
        "teams_message_id": message_id,
        "teams_thread_id": message.get("thread_id"),
        "created_at": now_iso(),
        "updated_at": now_iso()
    }
    await db.test_plans.insert_one(plan_doc)
    
    # 4. Schedule the execution
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines
    
    execution_id = new_id("exec_teams_")
    exec_doc = {
        "id": execution_id,
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "plan_id": plan_id,
        "plan_name": plan_doc["name"],
        "status": "queued",
        "control": "running",
        "total_cases": len(formatted_cases),
        "completed_cases": 0,
        "passed": 0,
        "failed": 0,
        "started_at": now_iso(),
        "finished_at": None,
        "trigger": "teams_integration",
        "agent_thread": {
            "provider": "teams",
            "thread_id": message.get("thread_id"),
            "message_id": message_id
        }
    }
    await db.executions.insert_one(exec_doc)
    
    # Run the tests in the background
    engines = normalize_engines(None, project_default=(project.get("browser_engine") or "chromium"))
    await enqueue_execution(
        db,
        execution_id=execution_id,
        project_id=project_id,
        plan_id=plan_id,
        parallelism=project.get("parallelism") or 1,
        requested_engines=engines
    )
    
    # 5. Create traceability link
    run_record = {
        "id": f"teams_run_{uuid.uuid4().hex[:12]}",
        "project_id": project_id,
        "message_id": message_id,
        "thread_id": message.get("thread_id"),
        "content": message.get("content"),
        "extracted_requirements": req_summary,
        "generated_plan_id": plan_id,
        "generated_execution_id": execution_id,
        "status": "running",
        "created_at": now_iso(),
        "updated_at": now_iso()
    }
    await db.teams_integration_runs.insert_one(run_record)
    
    # Fire and forget watch execution to generate the test report
    asyncio.create_task(watch_execution_and_report(db, project, run_record))
    
    return run_record


async def watch_execution_and_report(db, project: Dict[str, Any], run_record: Dict[str, Any]) -> None:
    """Watch the test execution in the background and generate the Test Report once finished."""
    exec_id = run_record["generated_execution_id"]
    project_id = project["id"]
    
    logger.info("Teams Monitor: Watching execution %s to completion", exec_id)
    
    # Poll for completion (maximum 10 minutes)
    for _ in range(60):
        await asyncio.sleep(10)
        execution = await db.executions.find_one({"id": exec_id}, {"_id": 0})
        if not execution:
            break
            
        status = execution.get("status")
        if status in ("passed", "failed", "stopped"):
            # Completed! Generate report.
            logger.info("Teams Monitor: Execution %s completed with status %s", exec_id, status)
            
            # Fetch case runs
            case_runs = await db.case_runs.find({"execution_id": exec_id}, {"_id": 0}).to_list(100)
            
            # Compile detailed Markdown report
            report_lines = [
                f"# Teams Integration Test Report",
                f"",
                f"- **Project**: {project.get('name')}",
                f"- **Teams Discussion ID**: `{run_record.get('thread_id')}`",
                f"- **Extracted Requirements**: {run_record.get('extracted_requirements')}",
                f"- **Test Plan ID**: `{run_record.get('generated_plan_id')}`",
                f"- **Execution ID**: `{exec_id}`",
                f"- **Status**: **{status.upper()}**",
                f"- **Summary**: {execution.get('passed', 0)} Passed · {execution.get('failed', 0)} Failed",
                f"- **Completed At**: {now_iso()}",
                f"",
                f"## Scenarios Run and Evidence",
                f""
            ]
            
            for cr in case_runs:
                c_status = cr.get("status", "unknown")
                badge = "✅ PASS" if c_status == "passed" else "❌ FAIL"
                report_lines.append(f"### Case: {cr.get('case_name')} — **{badge}**")
                report_lines.append(f"*{cr.get('description', 'No description')}*")
                report_lines.append(f"")
                report_lines.append(f"#### Steps:")
                for step in cr.get("step_results") or []:
                    step_status = "✅" if step.get("status") == "passed" else "❌"
                    report_lines.append(f"- {step_status} Step {step.get('index', 0)+1}: {step.get('action')} -> *{step.get('description')}*")
                if cr.get("error"):
                    report_lines.append(f"")
                    report_lines.append(f"**Error Details**:")
                    report_lines.append(f"```")
                    report_lines.append(cr.get("error"))
                    report_lines.append(f"```")
                report_lines.append(f"")
                
            report_content = "\n".join(report_lines)
            
            # Save Test Report
            report_id = f"report_teams_{uuid.uuid4().hex[:12]}"
            report_doc = {
                "id": report_id,
                "project_id": project_id,
                "execution_id": exec_id,
                "status": status,
                "markdown_content": report_content,
                "created_at": now_iso()
            }
            await db.teams_test_reports.insert_one(report_doc)
            
            # Update run record
            await db.teams_integration_runs.update_one(
                {"id": run_record["id"]},
                {
                    "$set": {
                        "status": "completed",
                        "test_report_id": report_id,
                        "execution_status": status,
                        "updated_at": now_iso()
                    }
                }
            )
            
            # Try to send proactive notification back to Teams if bot credentials or outgoing webhooks exist
            try:
                from agent_bot import bot_configured, get_conversation_reference, send_activity
                if bot_configured():
                    ref = await get_conversation_reference(db, run_record["thread_id"])
                    if ref:
                        passed_n = execution.get("passed", 0)
                        failed_n = execution.get("failed", 0)
                        total_n = execution.get("total_cases", 0)
                        
                        card_body = [
                            {"type": "TextBlock", "size": "Large", "weight": "Bolder",
                             "text": f"📋 Teams Test Run Complete — {status.upper()}", "wrap": True},
                            {"type": "TextBlock", "text": f"Greenlight executed the plan generated from your discussion. Results: **{passed_n}/{total_n} passed**.", "wrap": True},
                            {"type": "FactSet", "facts": [
                                {"title": "Requirements", "value": run_record["extracted_requirements"]},
                                {"title": "Execution ID", "value": exec_id}
                            ]}
                        ]
                        card = {
                            "type": "AdaptiveCard",
                            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                            "version": "1.4",
                            "body": card_body,
                            "actions": [
                                {
                                    "type": "Action.OpenUrl",
                                    "title": "Open Execution",
                                    "url": f"http://localhost:3000/projects/{project_id}/executions/{exec_id}"
                                }
                            ]
                        }
                        await send_activity(
                            ref["service_url"], ref["conversation_id"],
                            {"attachments": [{
                                "contentType": "application/vnd.microsoft.card.adaptive",
                                "content": card
                            }]}
                        )
            except Exception:
                logger.warning("Teams Monitor: Failed to send proactive completion notification")
                
            return
            
    # Timeout/Not found
    logger.warning("Teams Monitor: Execution %s timed out or went missing without completing", exec_id)
    await db.teams_integration_runs.update_one(
        {"id": run_record["id"]},
        {
            "$set": {
                "status": "failed",
                "reason": "Execution timed out",
                "updated_at": now_iso()
            }
        }
    )


async def teams_monitor_loop(db) -> None:
    """Forever loop: poll Microsoft Teams channel messages and kick off QA execution pipeline."""
    logger.info("Microsoft Teams Conversation Integration starting.")
    await asyncio.sleep(10) # warm up
    
    while True:
        try:
            cursor = db.projects.find({"integrations.teams_monitor.enabled": True}, {"_id": 0})
            projects: List[Dict] = await cursor.to_list(100)
            
            for project in projects:
                # 1. Fetch channel messages
                messages = await get_teams_messages(db, project)
                
                for msg in messages:
                    # 2. Check if already processed
                    existing = await db.teams_integration_runs.find_one({
                        "project_id": project["id"],
                        "message_id": msg["message_id"]
                    })
                    if existing:
                        continue
                        
                    # 3. Process new message
                    await process_single_message(db, project, msg)
                    
        except Exception as e:
            logger.exception("Error in teams_monitor_loop: %s", e)
            
        await asyncio.sleep(60) # check every minute

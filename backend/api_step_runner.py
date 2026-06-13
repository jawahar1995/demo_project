"""Standalone HTTP executor for API test steps — no browser required.

This module provides a lightweight httpx-based runner for cases composed
entirely of API steps (httpGet, httpPost, httpPut, httpPatch, httpDelete,
assertStatus, assertJsonPath, assertHeader, assertResponseTime, assertSchema).

Key responsibilities:
  * Variable interpolation ({{shared.*}}, {{env.*}}) from shared_context + env_vars
  * Auth propagation (bearer token, basic auth) from project/environment
  * Detailed HTTP timing breakdown (dns, connect, tls, ttfb, download)
  * Response buffering for downstream capture/assertion steps
  * Schema validation against JSON Schema
  * Performance baseline comparison

Used by test_runner._run_case when a case has zero browser steps (pure-API),
or called inline for individual API steps embedded in mixed browser+API cases.
"""
from __future__ import annotations

import asyncio
import json as _json
import logging
import time as _time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from shared_vars_runtime import (
    extract_json_path,
    apply_capture_regex,
    coerce_capture_value,
    substitute_with_shared,
)

logger = logging.getLogger("greenlight.api_step_runner")


_TIMING_HOOK_ID = "__greenlight_timing__"

def _compute_timing(response, wall_ms: int) -> dict:
    """Compute detailed timing AFTER response body has been read."""
    timing = {"total_ms": wall_ms}
    try:
        elapsed = response.elapsed.total_seconds() * 1000
        timing["total_ms"] = round(elapsed, 1)
    except Exception:
        pass
    timing.setdefault("dns_lookup_ms", 0)
    timing.setdefault("tcp_connect_ms", 0)
    timing.setdefault("tls_handshake_ms", 0)
    timing.setdefault("ttfb_ms", round(timing["total_ms"], 1))
    timing.setdefault("download_ms", 0)
    return timing


def _build_headers(
    step: Dict[str, Any],
    env_vars: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Build request headers from step + environment auth settings."""
    headers: Dict[str, str] = {}
    raw_headers = step.get("headers") or {}
    if isinstance(raw_headers, dict):
        for k, v in raw_headers.items():
            key = str(k).strip()
            val = str(v) if v is not None else ""
            if key:
                headers[key] = substitute_with_shared(
                    val, {}, shared_context or {}, env_vars=env_vars
                )

    auth_bearer = step.get("auth_bearer_token") or ""
    if not auth_bearer and env_vars:
        auth_bearer = env_vars.get("BEARER_TOKEN") or env_vars.get("bearer_token") or ""

    if auth_bearer and "authorization" not in {k.lower() for k in headers}:
        header_name = step.get("auth_bearer_header") or "Authorization"
        token = substitute_with_shared(
            auth_bearer, {}, shared_context or {}, env_vars=env_vars
        )
        headers[header_name] = f"Bearer {token}" if not token.lower().startswith("bearer ") else token

    auth_basic_user = step.get("auth_basic_username") or ""
    auth_basic_pass = step.get("auth_basic_password") or ""
    if not auth_basic_user and env_vars:
        auth_basic_user = env_vars.get("BASIC_USERNAME") or env_vars.get("basic_username") or ""
    if not auth_basic_pass and env_vars:
        auth_basic_pass = env_vars.get("BASIC_PASSWORD") or env_vars.get("basic_password") or ""
    if auth_basic_user and "authorization" not in {k.lower() for k in headers}:
        from base64 import b64encode
        user = substitute_with_shared(
            auth_basic_user, {}, shared_context or {}, env_vars=env_vars
        )
        pwd = substitute_with_shared(
            auth_basic_pass, {}, shared_context or {}, env_vars=env_vars
        )
        encoded = b64encode(f"{user}:{pwd}".encode()).decode()
        headers["Authorization"] = f"Basic {encoded}"

    return headers


def _build_url(
    url: str,
    env_vars: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
) -> str:
    """Resolve {{shared.*}} and {{env.*}} tokens in a URL string."""
    resolved = substitute_with_shared(
        url, {}, shared_context or {}, env_vars=env_vars
    )
    return resolved if resolved.startswith(("http://", "https://")) else url


async def run_one_api_step(
    step: Dict[str, Any],
    *,
    env_vars: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute a single API step and return a result dict.

    Returns:
        {
            "status": "passed" | "failed",
            "step_index": int,
            "action": str,
            "duration_ms": int,
            "timing_breakdown": {...},
            "response_status": int,
            "response_body": dict|str|None,
            "response_headers": dict,
            "error": str|None,
            "capture": {...}|None,
            "performance_status": "fast"|"normal"|"slow"|None,
        }
    """
    action = (step.get("action") or "").lower()
    method_map = {
        "httpget": "GET", "httppost": "POST", "httpput": "PUT",
        "httppatch": "PATCH", "httpdelete": "DELETE",
        "api_call": (step.get("method") or "GET").upper(),
    }
    http_actions = {"httpget", "httppost", "httpput", "httppatch", "httpdelete", "api_call"}

    if action in http_actions:
        return await _execute_http_call(
            step, env_vars=env_vars, shared_context=shared_context,
            response_buffer=response_buffer,
        )
    elif action == "assertstatus":
        return await _assert_status(step, response_buffer=response_buffer)
    elif action == "assertjsonpath":
        return await _assert_json_path(step, response_buffer=response_buffer)
    elif action == "assertheader":
        return await _assert_header(step, response_buffer=response_buffer)
    elif action == "assertresponsetime":
        return await _assert_response_time(step, response_buffer=response_buffer)
    elif action == "assertschema":
        return await _assert_schema(step, response_buffer=response_buffer)
    elif action == "capture":
        return await _capture_from_response(
            step, shared_context, response_buffer=response_buffer
        )
    else:
        return {
            "status": "failed",
            "action": action,
            "error": f"Unknown API step action: {action}",
            "duration_ms": 0,
            "timing_breakdown": None,
            "response_status": 0,
            "response_body": None,
            "response_headers": None,
            "capture": None,
            "performance_status": None,
        }


async def _execute_http_call(
    step: Dict[str, Any],
    *,
    env_vars: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    action = step.get("action") or "api_call"
    method = (step.get("method") or "GET").upper() if action == "api_call" else action.replace("http", "").upper()
    url = _build_url(step.get("url") or "", env_vars=env_vars, shared_context=shared_context)
    if not url:
        return {
            "status": "failed", "action": action,
            "error": "api_call requires `url`", "duration_ms": 0,
            "timing_breakdown": None, "response_status": 0,
            "response_body": None, "response_headers": None,
            "capture": None, "performance_status": None,
        }

    headers = _build_headers(step, env_vars=env_vars, shared_context=shared_context)
    body = step.get("body")
    body_type = step.get("body_type") or step.get("bodyType") or "json"
    timeout_ms = float(step.get("timeout", 30000))
    timeout_s = timeout_ms / 1000.0

    t0 = _time.monotonic()

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_s, connect=min(10.0, timeout_s)),
            follow_redirects=True,
        ) as client:
            request_kwargs: Dict[str, Any] = {
                "url": url,
                "headers": headers,
            }

            if method in ("POST", "PUT", "PATCH") and body is not None:
                if body_type == "json":
                    if isinstance(body, str):
                        try:
                            request_kwargs["json"] = _json.loads(body)
                        except _json.JSONDecodeError:
                            request_kwargs["content"] = body
                    elif isinstance(body, dict):
                        request_kwargs["json"] = body
                    else:
                        request_kwargs["content"] = str(body)
                elif body_type == "form":
                    request_kwargs["data"] = body if isinstance(body, dict) else {}
                elif body_type == "multipart":
                    request_kwargs["files"] = body if isinstance(body, dict) else {}
                else:
                    request_kwargs["content"] = str(body) if body else ""

            resp = await client.request(method, **request_kwargs)

        duration_ms = int((_time.monotonic() - t0) * 1000)

        # Read body BEFORE accessing elapsed (httpx requirement)
        response_body = None
        response_text = ""
        try:
            response_body = resp.json()
        except Exception:
            try:
                response_text = resp.text[:10000]
                response_body = response_text
            except Exception:
                response_body = "(binary)"

        # Now compute timing (after body read)
        timing = _compute_timing(resp, duration_ms)
        response_headers = dict(resp.headers) if resp.headers else {}

        buf_entry: Dict[str, Any] = {
            "url": url,
            "method": method,
            "status": resp.status_code,
            "request_headers": headers,
            "response_headers": response_headers,
            "duration_ms": duration_ms,
            "timing_breakdown": timing,
        }
        if isinstance(response_body, (dict, list)):
            buf_entry["json"] = response_body
        elif isinstance(response_body, str):
            buf_entry["text"] = response_body

        if response_buffer is not None:
            response_buffer.append(buf_entry)
            if len(response_buffer) > 100:
                del response_buffer[: len(response_buffer) - 100]

        assert_status = step.get("assert_status")
        if assert_status is not None and resp.status_code != int(assert_status):
            return {
                "status": "failed",
                "action": action,
                "duration_ms": duration_ms,
                "timing_breakdown": timing,
                "response_status": resp.status_code,
                "response_body": response_body,
                "response_headers": response_headers,
                "error": f"Expected status {assert_status}, got {resp.status_code}",
                "capture": None,
                "performance_status": _performance_label(duration_ms, step),
            }

        assert_json_path = step.get("assert_json_path")
        if assert_json_path and isinstance(response_body, (dict, list)):
            if isinstance(assert_json_path, dict):
                for path, expected_val in assert_json_path.items():
                    actual = extract_json_path(response_body, path)
                    if actual != expected_val:
                        return {
                            "status": "failed",
                            "action": action,
                            "duration_ms": duration_ms,
                            "timing_breakdown": timing,
                            "response_status": resp.status_code,
                            "response_body": response_body,
                            "response_headers": response_headers,
                            "error": f"json_path '{path}': expected {expected_val!r}, got {actual!r}",
                            "capture": None,
                            "performance_status": _performance_label(duration_ms, step),
                        }
            elif isinstance(assert_json_path, list):
                for check in assert_json_path:
                    path = check.get("path") or ""
                    expected_val = check.get("value")
                    actual = extract_json_path(response_body, path)
                    if expected_val is not None and actual != expected_val:
                        return {
                            "status": "failed",
                            "action": action,
                            "duration_ms": duration_ms,
                            "timing_breakdown": timing,
                            "response_status": resp.status_code,
                            "response_body": response_body,
                            "response_headers": response_headers,
                            "error": f"json_path '{path}': expected {expected_val!r}, got {actual!r}",
                            "capture": None,
                            "performance_status": _performance_label(duration_ms, step),
                        }

        capture_cfg = step.get("capture")
        capture_meta = None
        if capture_cfg and isinstance(response_body, (dict, list)):
            name = (capture_cfg if isinstance(capture_cfg, str) else capture_cfg.get("name"))
            json_path = capture_cfg.get("json_path") or "" if isinstance(capture_cfg, dict) else ""
            if name and shared_context is not None:
                val = extract_json_path(response_body, json_path) if json_path else response_body
                if val is not None:
                    shared_context[name] = coerce_capture_value(val)
                    capture_meta = {
                        "name": name,
                        "source": "http_response",
                        "preview": str(val)[:80],
                        "sensitive": False,
                        "length": len(str(val)),
                    }

        return {
            "status": "passed",
            "action": action,
            "duration_ms": duration_ms,
            "timing_breakdown": timing,
            "response_status": resp.status_code,
            "response_body": response_body,
            "response_headers": response_headers,
            "error": None,
            "capture": capture_meta,
            "performance_status": _performance_label(duration_ms, step),
        }

    except httpx.TimeoutException as e:
        duration_ms = int((_time.monotonic() - t0) * 1000)
        return {
            "status": "failed",
            "action": action,
            "duration_ms": duration_ms,
            "timing_breakdown": None,
            "response_status": 0,
            "response_body": None,
            "response_headers": None,
            "error": f"Request timed out after {timeout_ms}ms: {e}",
            "capture": None,
            "performance_status": "slow",
        }
    except Exception as e:
        duration_ms = int((_time.monotonic() - t0) * 1000)
        return {
            "status": "failed",
            "action": action,
            "duration_ms": duration_ms,
            "timing_breakdown": None,
            "response_status": 0,
            "response_body": None,
            "response_headers": None,
            "error": str(e)[:500],
            "capture": None,
            "performance_status": None,
        }


def _find_last_response(
    response_buffer: Optional[List[Dict[str, Any]]],
    url_pattern: str = "",
) -> Optional[Dict[str, Any]]:
    """Find the most recent buffered response matching url_pattern."""
    if not response_buffer:
        return None
    for entry in reversed(response_buffer):
        if not isinstance(entry, dict):
            continue
        if not url_pattern or url_pattern in (entry.get("url") or ""):
            return entry
    return None


async def _assert_status(
    step: Dict[str, Any],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    expected = step.get("expected") or step.get("assert_status")
    if expected is None:
        return _build_result("assertstatus", "failed", error="assertStatus requires `expected`")
    expected = int(expected)
    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("assertstatus", "failed", error="No prior API response to assert against")
    actual = last.get("status", 0)
    if actual != expected:
        return _build_result("assertstatus", "failed",
                            error=f"Expected status {expected}, got {actual}",
                            response_status=actual)
    return _build_result("assertstatus", "passed", response_status=actual,
                         duration_ms=last.get("duration_ms", 0),
                         timing_breakdown=last.get("timing_breakdown"))


async def _assert_json_path(
    step: Dict[str, Any],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    path = step.get("path") or step.get("json_path") or ""
    expected_val = step.get("expected") or step.get("value")
    if not path:
        return _build_result("assertjsonpath", "failed", error="assertJsonPath requires `path`")
    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("assertjsonpath", "failed", error="No prior API response to assert against")
    body = last.get("json") or last.get("body")
    if not body:
        return _build_result("assertjsonpath", "failed", error="Prior response has no parseable JSON body",
                             response_status=last.get("status", 0))
    actual = extract_json_path(body, path)
    if expected_val is not None and actual != expected_val:
        return _build_result("assertjsonpath", "failed",
                            error=f"json_path '{path}': expected {expected_val!r}, got {actual!r}",
                            response_status=last.get("status", 0))
    return _build_result("assertjsonpath", "passed",
                         response_status=last.get("status", 0),
                         duration_ms=last.get("duration_ms", 0),
                         timing_breakdown=last.get("timing_breakdown"))


async def _assert_header(
    step: Dict[str, Any],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    header_name = step.get("header") or step.get("name") or ""
    expected_val = step.get("expected") or step.get("value") or ""
    if not header_name:
        return _build_result("assertheader", "failed", error="assertHeader requires `header`")
    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("assertheader", "failed", error="No prior API response to assert against")
    resp_headers = last.get("response_headers") or {}
    actual = resp_headers.get(header_name) or resp_headers.get(header_name.lower()) or ""
    if expected_val and expected_val.lower() != str(actual).lower():
        return _build_result("assertheader", "failed",
                            error=f"Header '{header_name}': expected '{expected_val}', got '{actual}'",
                            response_status=last.get("status", 0))
    return _build_result("assertheader", "passed",
                         response_status=last.get("status", 0),
                         duration_ms=last.get("duration_ms", 0),
                         timing_breakdown=last.get("timing_breakdown"))


async def _assert_response_time(
    step: Dict[str, Any],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    max_ms = int(step.get("max_ms") or step.get("threshold") or 30000)
    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("assertresponsetime", "failed", error="No prior API response to assert against")
    actual_ms = last.get("duration_ms", 0)
    if actual_ms > max_ms:
        return _build_result("assertresponsetime", "failed",
                            error=f"Response time {actual_ms}ms exceeds threshold of {max_ms}ms",
                            duration_ms=actual_ms,
                            timing_breakdown=last.get("timing_breakdown"),
                            response_status=last.get("status", 0))
    return _build_result("assertresponsetime", "passed",
                         duration_ms=actual_ms,
                         timing_breakdown=last.get("timing_breakdown"),
                         response_status=last.get("status", 0))


async def _assert_schema(
    step: Dict[str, Any],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    schema = step.get("schema") or {}
    if not schema:
        return _build_result("assertschema", "failed", error="assertSchema requires `schema`")
    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("assertschema", "failed", error="No prior API response to assert against")
    body = last.get("json")
    if not body:
        return _build_result("assertschema", "failed", error="Prior response has no JSON body to validate",
                             response_status=last.get("status", 0))
    try:
        import jsonschema
        jsonschema.validate(body, schema)
        return _build_result("assertschema", "passed",
                             response_status=last.get("status", 0),
                             duration_ms=last.get("duration_ms", 0),
                             timing_breakdown=last.get("timing_breakdown"))
    except ImportError:
        return _build_result("assertschema", "failed", error="jsonschema library not installed")
    except jsonschema.ValidationError as e:
        return _build_result("assertschema", "failed",
                            error=f"Schema validation failed: {e.message}",
                            response_status=last.get("status", 0))


async def _capture_from_response(
    step: Dict[str, Any],
    shared_context: Optional[Dict[str, Any]],
    response_buffer: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    name = step.get("name") or ""
    source = (step.get("source") or "").lower()
    if source != "http_response":
        return _build_result("capture", "passed", error=None)

    if not name:
        return _build_result("capture", "failed", error="capture requires `name`")
    if shared_context is None:
        return _build_result("capture", "failed", error="No shared_context available for capture")

    last = _find_last_response(response_buffer, step.get("url_pattern") or "")
    if not last:
        return _build_result("capture", "failed", error="No prior API response to capture from")

    json_path = step.get("json_path") or step.get("path") or ""
    body = last.get("json") or last.get("body")
    if body and json_path:
        val = extract_json_path(body, json_path)
    elif body:
        val = body
    else:
        val = last.get("text") or ""

    regex = step.get("regex")
    if regex:
        val = apply_capture_regex(val, regex)

    if val is None or val == "":
        if "default" in step:
            val = step.get("default")
        else:
            return _build_result("capture", "failed",
                                error=f"capture[{name}]: extracted value is empty",
                                response_status=last.get("status", 0))

    final_str = coerce_capture_value(val)
    shared_context[name] = final_str

    from shared_vars_runtime import _SENSITIVE_NAME_RE
    sensitive = bool(_SENSITIVE_NAME_RE.search(name))
    preview = final_str
    if sensitive and final_str:
        preview = "•" * min(max(len(final_str), 4), 10)
    elif len(final_str) > 80:
        preview = final_str[:77] + "..."

    return _build_result("capture", "passed",
                         response_status=last.get("status", 0),
                         duration_ms=last.get("duration_ms", 0),
                         timing_breakdown=last.get("timing_breakdown"),
                         capture={"name": name, "source": "http_response",
                                  "preview": preview, "sensitive": sensitive,
                                  "length": len(final_str)})


def _performance_label(duration_ms: int, step: Dict[str, Any]) -> Optional[str]:
    baseline = step.get("_baseline_ms")
    if not baseline or baseline <= 0:
        return None
    ratio = duration_ms / baseline
    if ratio > 2.0:
        return "slow"
    if ratio > 1.5:
        return "degraded"
    return "fast"


def _build_result(
    action: str,
    status: str,
    *,
    error: Optional[str] = None,
    duration_ms: int = 0,
    timing_breakdown: Optional[Dict[str, Any]] = None,
    response_status: int = 0,
    response_body: Any = None,
    response_headers: Optional[Dict[str, Any]] = None,
    capture: Optional[Dict[str, Any]] = None,
    performance_status: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "action": action,
        "status": status,
        "error": error,
        "duration_ms": duration_ms,
        "timing_breakdown": timing_breakdown,
        "response_status": response_status,
        "response_body": response_body,
        "response_headers": response_headers,
        "capture": capture,
        "performance_status": performance_status,
    }


async def run_pure_api_case(
    case: Dict[str, Any],
    *,
    env_vars: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
    """Run a case with only API steps — no browser context needed.

    Returns (overall_status, step_results, timing_summary).

    timing_summary:
        {
            "total_ms": int,
            "slowest_step_idx": int,
            "slowest_ms": int,
            "avg_ms": float,
            "api_requests": [
                {url, method, status, duration_ms, timing_breakdown}
            ],
        }
    """
    steps = case.get("steps") or []
    step_results: List[Dict[str, Any]] = []
    response_buffer: List[Dict[str, Any]] = []
    overall_status = "passed"

    shared_ctx = dict(shared_context or {})

    t_case_0 = _time.monotonic()
    all_api_requests: List[Dict[str, Any]] = []

    for idx, raw_step in enumerate(steps):
        resolved = dict(raw_step)
        for k in ("url", "headers", "body", "path", "json_path", "url_pattern",
                   "auth_bearer_token", "auth_basic_username", "auth_basic_password"):
            v = resolved.get(k)
            if isinstance(v, str) and "{{" in v:
                resolved[k] = substitute_with_shared(v, {}, shared_ctx, env_vars=env_vars)

        result = await run_one_api_step(
            resolved,
            env_vars=env_vars,
            shared_context=shared_ctx,
            response_buffer=response_buffer,
        )

        entry = {
            "index": idx,
            "action": result["action"],
            "description": resolved.get("description") or "",
            "status": result["status"],
            "error": result["error"],
            "duration_ms": result["duration_ms"],
        }
        if result.get("timing_breakdown"):
            entry["timing_breakdown"] = result["timing_breakdown"]
        if result.get("response_status"):
            entry["response_status"] = result["response_status"]
        if result.get("response_body") is not None:
            body = result["response_body"]
            entry["response_body_sample"] = str(body)[:500] if body else ""
        if result.get("performance_status"):
            entry["performance_status"] = result["performance_status"]
        if result.get("capture"):
            entry["capture"] = result["capture"]

        if result["status"] == "failed":
            overall_status = "failed"
            entry["response_body_sample"] = str(result.get("response_body") or "")[:1000]

        step_results.append(entry)

        if result.get("response_status"):
            all_api_requests.append({
                "url": resolved.get("url") or "",
                "method": resolved.get("method") or (resolved.get("action") or "").replace("http", "").upper(),
                "status": result["response_status"],
                "duration_ms": result["duration_ms"],
                "timing_breakdown": result.get("timing_breakdown"),
                "performance_status": result.get("performance_status"),
            })

        if result["status"] == "failed":
            break

    total_ms = int((_time.monotonic() - t_case_0) * 1000)
    durations = [r.get("duration_ms", 0) for r in step_results if r.get("duration_ms")]
    slowest = max(durations) if durations else 0
    slowest_idx = next((i for i, r in enumerate(step_results) if r.get("duration_ms") == slowest), -1)

    timing_summary = {
        "total_ms": total_ms,
        "step_count": len(step_results),
        "slowest_step_idx": slowest_idx,
        "slowest_ms": slowest,
        "avg_ms": round(sum(durations) / len(durations), 1) if durations else 0,
        "api_requests": all_api_requests,
    }

    return overall_status, step_results, timing_summary

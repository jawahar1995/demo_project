"""API endpoint clustering and case generation for plan orchestration.

Groups intercepted API calls by URL path prefix into collections,
then generates contract-test cases (happy path + auth failure) per endpoint.

Used by plan_orchestrator during the 5-phase pipeline to produce
api_collection modules alongside browser test modules.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any, Dict, List
from urllib.parse import urlparse


COLLECTION_NAMES: Dict[str, str] = {
    "auth":      "Auth API",
    "login":     "Auth API",
    "register":  "Auth API",
    "token":     "Auth API",
    "user":      "Users API",
    "users":     "Users API",
    "profile":   "Users API",
    "account":   "Users API",
    "project":   "Projects API",
    "projects":  "Projects API",
    "task":      "Tasks API",
    "tasks":     "Tasks API",
    "search":    "Search API",
    "analytics": "Analytics API",
    "report":    "Reports API",
    "settings":  "Settings API",
    "admin":     "Admin API",
    "graphql":   "GraphQL",
    "webhook":   "Webhooks API",
    "upload":    "Files API",
    "file":      "Files API",
    "files":     "Files API",
}


def cluster_api_endpoints(surfaces: list) -> dict:
    """Group intercepted API calls by URL path prefix into collections.

    Args:
        surfaces: list of Surface objects or dicts with api_endpoints field.

    Returns:
        {collection_name: [endpoint_dicts]} keyed by friendly path prefix name.
    """
    all_endpoints: list = []
    seen_urls: set = set()

    for surf in (surfaces or []):
        eps = (
            getattr(surf, "api_endpoints", None)
            or (surf.get("api_endpoints") if isinstance(surf, dict) else None)
            or []
        )
        if not eps:
            continue
        for ep in eps:
            if not isinstance(ep, dict):
                continue
            norm = ep.get("norm_url") or ep.get("url", "")
            if norm and norm not in seen_urls:
                seen_urls.add(norm)
                all_endpoints.append(ep)

    if not all_endpoints:
        return {}

    buckets: Dict[str, list] = defaultdict(list)

    for ep in all_endpoints:
        norm = ep.get("norm_url") or ep.get("url", "")
        try:
            parsed = urlparse(norm)
            segments = [
                s for s in parsed.path.strip("/").split("/")
                if s and s != "{id}"
            ]
            # Skip common API prefixes (api, v1, v2, rest, services)
            skip_prefixes = {"api", "v1", "v2", "v3", "v4", "rest", "services", "rpc", "query"}
            idx = 0
            while idx < len(segments) and segments[idx].lower() in skip_prefixes:
                idx += 1
            prefix = segments[idx].lower() if idx < len(segments) else "root"
        except Exception:
            prefix = "root"

        collection_name = COLLECTION_NAMES.get(prefix, f"{prefix.capitalize()} API")
        buckets[collection_name].append(ep)

    return dict(buckets)


def generate_api_collection_cases(
    collection_name: str,
    endpoints: list,
) -> list:
    """Generate test cases for an API collection.

    Each endpoint becomes a case with:
      - HTTP step (happy path with auth)
      - Auth-failure variant (no token)

    Returns a list of case dicts with 'produces'/'consumes' stubs.
    """
    cases = []
    for ep in endpoints[:30]:
        norm = ep.get("norm_url") or ep.get("url", "")
        method = (ep.get("method") or "GET").upper()

        http_methods = {"GET": "httpget", "POST": "httppost", "PUT": "httpput",
                        "PATCH": "httppatch", "DELETE": "httpdelete"}

        happy_case = {
            "name": f"{method} {norm}",
            "description": f"Verify {method} {norm} returns expected response",
            "priority": "high" if method in ("POST", "PUT", "DELETE") else "medium",
            "steps": [{
                "action": http_methods.get(method, "api_call"),
                "method": method,
                "url": norm,
                "headers": {"Content-Type": "application/json"},
                "assert_status": 200 if method == "GET" else (201 if method == "POST" else 200),
                "timeout": 30000,
            }],
            "produces": [],
            "consumes": [],
        }
        cases.append(happy_case)

        if norm and ("/api/" in norm or norm.startswith("http")):
            cases.append({
                "name": f"{method} {norm} (unauthenticated)",
                "description": f"Verify {method} {norm} rejects unauthenticated requests",
                "priority": "medium",
                "steps": [{
                    "action": http_methods.get(method, "api_call"),
                    "method": method,
                    "url": norm,
                    "assert_status": 401,
                    "timeout": 30000,
                }],
                "produces": [],
                "consumes": [],
            })

    return cases


def build_api_modules(surfaces: list) -> list:
    """Build API collection modules from intercepted endpoints.

    Returns a list of module dicts ready to merge into the plan.
    Each module has type='api_collection' for independent execution selection.

    Skips collections with fewer than 2 endpoints (too small to be meaningful).
    """
    clusters = cluster_api_endpoints(surfaces)
    if not clusters:
        return []

    modules: List[Dict[str, Any]] = []

    for collection_name, endpoints in clusters.items():
        if len(endpoints) < 2:
            continue

        cases = generate_api_collection_cases(collection_name, endpoints)
        if not cases:
            continue

        mod_id = f"api_mod_{uuid.uuid4().hex[:10]}"
        grp_id = f"api_grp_{uuid.uuid4().hex[:10]}"

        modules.append({
            "id": mod_id,
            "name": collection_name,
            "description": (
                f"API contract tests for {len(endpoints)} endpoints "
                "discovered during crawl"
            ),
            "type": "api_collection",
            "discovered_via": "api_intercept",
            "groups": [{
                "id": grp_id,
                "name": collection_name,
                "description": "Auto-generated API contract + auth tests",
                "cases": [
                    {**c, "id": f"api_case_{uuid.uuid4().hex[:10]}"}
                    for c in cases
                ],
            }],
        })

    return modules

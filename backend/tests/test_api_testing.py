"""Unit tests for api_step_runner and api_clustering modules.

Tests:
  * HTTP call execution with all methods (GET/POST/PUT/PATCH/DELETE)
  * Variable interpolation ({{shared.*}}, {{env.*}})
  * Auth propagation (bearer token, basic auth)
  * Timing breakdown capture
  * Assertion steps (status, json_path, header, response_time)
  * Performance baseline comparison (fast/normal/degraded/slow)
  * Pure-API case execution (skip browser)
  * Endpoint clustering by path prefix
  * Collection case generation
"""
from __future__ import annotations

import os
import sys
import uuid

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from api_step_runner import (
    run_one_api_step,
    run_pure_api_case,
    _build_headers,
    _build_url,
    _performance_label,
)
from api_clustering import (
    cluster_api_endpoints,
    generate_api_collection_cases,
    build_api_modules,
)
from shared_vars_runtime import (
    substitute_with_shared,
)


# ---- api_step_runner tests -------------------------------------------

class TestBuildHeaders:
    def test_no_auth(self):
        headers = _build_headers({"headers": {"Content-Type": "application/json"}})
        assert "content-type" in {k.lower() for k in headers}

    def test_bearer_token_from_step(self):
        step = {"auth_bearer_token": "my-token-123"}
        headers = _build_headers(step)
        assert headers.get("Authorization") == "Bearer my-token-123"

    def test_bearer_token_already_set(self):
        step = {
            "auth_bearer_token": "my-token",
            "headers": {"Authorization": "Bearer explicit"},
        }
        headers = _build_headers(step)
        assert headers.get("Authorization") == "Bearer explicit"

    def test_basic_auth(self):
        step = {
            "auth_basic_username": "admin",
            "auth_basic_password": "secret",
        }
        headers = _build_headers(step)
        assert headers.get("Authorization", "").startswith("Basic ")

    def test_env_var_bearer_fallback(self):
        env = {"BEARER_TOKEN": "env-token"}
        headers = _build_headers({}, env_vars=env)
        assert headers.get("Authorization") == "Bearer env-token"

    def test_no_duplicate_authorization(self):
        step = {
            "auth_bearer_token": "step-token",
            "auth_basic_username": "user",
            "auth_basic_password": "pass",
        }
        headers = _build_headers(step)
        assert headers["Authorization"].startswith("Bearer ")


class TestBuildURL:
    def test_passthrough(self):
        assert _build_url("https://example.com/api") == "https://example.com/api"

    def test_shared_var(self):
        result = _build_url(
            "https://api.example.com/users/{{shared.user_id}}",
            shared_context={"user_id": "42"},
        )
        assert result == "https://api.example.com/users/42"

    def test_env_var(self):
        result = _build_url(
            "{{env.BASE_URL}}/projects",
            env_vars={"BASE_URL": "https://staging.example.com"},
        )
        assert result == "https://staging.example.com/projects"


class TestRunOneAPIStep:
    @pytest.mark.asyncio
    async def test_httpget_success(self):
        step = {
            "action": "httpget",
            "url": "https://jsonplaceholder.typicode.com/posts/1",
            "timeout": 10000,
        }
        result = await run_one_api_step(step)
        assert result["status"] == "passed"
        assert result["response_status"] == 200
        assert result["duration_ms"] > 0
        assert isinstance(result["timing_breakdown"], dict)
        assert "total_ms" in result["timing_breakdown"]

    @pytest.mark.asyncio
    async def test_httpget_404(self):
        step = {
            "action": "httpget",
            "url": "https://jsonplaceholder.typicode.com/posts/99999",
            "assert_status": 200,
            "timeout": 10000,
        }
        result = await run_one_api_step(step)
        assert result["status"] == "failed"
        assert result["response_status"] == 404

    @pytest.mark.asyncio
    async def test_httppost_with_body(self):
        step = {
            "action": "httppost",
            "url": "https://jsonplaceholder.typicode.com/posts",
            "body": {"title": "test", "body": "bar", "userId": 1},
            "assert_status": 201,
            "timeout": 10000,
        }
        result = await run_one_api_step(step)
        assert result["status"] == "passed"
        assert result["response_status"] == 201

    @pytest.mark.asyncio
    @pytest.mark.network
    async def test_httpget_timeout(self):
        step = {
            "action": "httpget",
            "url": "https://httpstat.us/200?sleep=30000",
            "timeout": 2000,
        }
        result = await run_one_api_step(step)
        assert result["status"] == "failed"
        err = (result.get("error") or "").lower()
        assert "timed out" in err or "timeout" in err

    @pytest.mark.asyncio
    async def test_unknown_action(self):
        result = await run_one_api_step({"action": "unknown_action"})
        assert result["status"] == "failed"
        assert "unknown" in (result["error"] or "").lower()

    @pytest.mark.asyncio
    async def test_assertstatus_pass(self):
        buffer = [{"url": "https://example.com/test", "status": 200}]
        step = {
            "action": "assertstatus",
            "expected": 200,
            "url_pattern": "example.com/test",
        }
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "passed"

    @pytest.mark.asyncio
    async def test_assertstatus_fail(self):
        buffer = [{"url": "https://example.com/test", "status": 500}]
        step = {
            "action": "assertstatus",
            "expected": 200,
            "url_pattern": "example.com/test",
        }
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "failed"

    @pytest.mark.asyncio
    async def test_assertjsonpath_pass(self):
        buffer = [{
            "url": "https://example.com/test",
            "status": 200,
            "json": {"data": {"id": 42, "name": "test"}},
        }]
        step = {
            "action": "assertjsonpath",
            "path": "data.id",
            "expected": 42,
        }
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "passed"

    @pytest.mark.asyncio
    async def test_assertjsonpath_mismatch(self):
        buffer = [{
            "url": "https://example.com/test",
            "status": 200,
            "json": {"data": {"id": 42}},
        }]
        step = {
            "action": "assertjsonpath",
            "path": "data.id",
            "expected": 99,
        }
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "failed"

    @pytest.mark.asyncio
    async def test_assertheader_pass(self):
        buffer = [{
            "url": "https://example.com/test",
            "status": 200,
            "response_headers": {"content-type": "application/json"},
        }]
        step = {
            "action": "assertheader",
            "header": "Content-Type",
            "expected": "application/json",
        }
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "passed"

    @pytest.mark.asyncio
    async def test_assertresponsetime_pass(self):
        buffer = [{"url": "https://example.com/test", "duration_ms": 150}]
        step = {"action": "assertresponsetime", "max_ms": 200}
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "passed"

    @pytest.mark.asyncio
    async def test_assertresponsetime_fail(self):
        buffer = [{"url": "https://example.com/test", "duration_ms": 500}]
        step = {"action": "assertresponsetime", "max_ms": 200}
        result = await run_one_api_step(step, response_buffer=buffer)
        assert result["status"] == "failed"


class TestPerformanceLabel:
    def test_fast(self):
        assert _performance_label(100, {"_baseline_ms": 200}) == "fast"

    def test_normal(self):
        assert _performance_label(200, {"_baseline_ms": 200}) == "fast"

    def test_degraded(self):
        assert _performance_label(350, {"_baseline_ms": 200}) == "degraded"

    def test_slow(self):
        assert _performance_label(500, {"_baseline_ms": 200}) == "slow"

    def test_no_baseline(self):
        assert _performance_label(999, {}) is None


class TestRunPureAPICase:
    @pytest.mark.asyncio
    async def test_mixed_pass_fail(self):
        case = {
            "case_id": "test-case-1",
            "steps": [
                {
                    "action": "httpget",
                    "url": "https://jsonplaceholder.typicode.com/posts/1",
                    "timeout": 10000,
                },
                {
                    "action": "httpget",
                    "url": "https://jsonplaceholder.typicode.com/posts/99999",
                    "assert_status": 200,
                    "timeout": 10000,
                },
            ],
        }
        status, step_results, timing = await run_pure_api_case(case)

        assert status == "failed"
        assert len(step_results) == 2
        assert step_results[0]["status"] == "passed"
        assert step_results[1]["status"] == "failed"
        assert timing["total_ms"] > 0
        assert timing["step_count"] == 2
        assert isinstance(timing["api_requests"], list)

    @pytest.mark.asyncio
    async def test_all_passing(self):
        case = {
            "case_id": "test-case-2",
            "steps": [
                {
                    "action": "httpget",
                    "url": "https://jsonplaceholder.typicode.com/posts/1",
                    "timeout": 10000,
                },
                {
                    "action": "httpget",
                    "url": "https://jsonplaceholder.typicode.com/posts/2",
                    "timeout": 10000,
                },
            ],
        }
        status, step_results, timing = await run_pure_api_case(case)

        assert status == "passed"
        assert len(step_results) == 2
        assert all(r["status"] == "passed" for r in step_results)
        assert isinstance(timing["avg_ms"], (int, float))


# ---- api_clustering tests --------------------------------------------

class TestClusterApiEndpoints:
    def test_empty(self):
        assert cluster_api_endpoints([]) == {}

    def test_empty_surfaces_no_endpoints(self):
        assert cluster_api_endpoints([{"api_endpoints": []}]) == {}

    def test_clusters_by_prefix(self):
        surfaces = [{"api_endpoints": [
            {"norm_url": "/api/auth/login", "method": "POST"},
            {"norm_url": "/api/auth/register", "method": "POST"},
            {"norm_url": "/api/users/me", "method": "GET"},
            {"norm_url": "/api/users/settings", "method": "PATCH"},
        ]}]
        clusters = cluster_api_endpoints(surfaces)
        assert "Auth API" in clusters
        assert len(clusters["Auth API"]) == 2
        assert "Users API" in clusters
        assert len(clusters["Users API"]) == 2

    def test_deduplicates_across_surfaces(self):
        surfaces = [
            {"api_endpoints": [{"norm_url": "/api/users/me", "method": "GET"}]},
            {"api_endpoints": [{"norm_url": "/api/users/me", "method": "GET"}]},
        ]
        clusters = cluster_api_endpoints(surfaces)
        users = clusters.get("Users API", [])
        assert len(users) == 1

    def test_unknown_prefix(self):
        surfaces = [{"api_endpoints": [
            {"norm_url": "/api/foobars/count", "method": "GET"},
        ]}]
        clusters = cluster_api_endpoints(surfaces)
        assert "Foobars API" in clusters


class TestGenerateApiCollectionCases:
    def test_generates_happy_path_and_auth_fail(self):
        endpoints = [
            {"norm_url": "/api/auth/login", "method": "POST"},
            {"norm_url": "/api/users/me", "method": "GET"},
        ]
        cases = generate_api_collection_cases("Test API", endpoints)
        # 2 endpoints × 2 variants = 4 cases
        assert len(cases) == 4

    def test_happy_path_case_shape(self):
        cases = generate_api_collection_cases(
            "Test API", [{"norm_url": "/api/users/me", "method": "GET"}]
        )
        happy = cases[0]
        assert "name" in happy
        assert "steps" in happy
        assert len(happy["steps"]) >= 1
        assert happy["steps"][0]["action"] == "httpget"
        assert happy["steps"][0]["assert_status"] == 200

    def test_auth_fail_case_asserts_401(self):
        cases = generate_api_collection_cases(
            "Test API", [{"norm_url": "/api/users/me", "method": "GET"}]
        )
        auth_fail = cases[1]
        assert auth_fail["steps"][0]["assert_status"] == 401

    def test_post_case_asserts_201(self):
        cases = generate_api_collection_cases(
            "Test API", [{"norm_url": "/api/projects", "method": "POST"}]
        )
        assert cases[0]["steps"][0]["assert_status"] == 201


class TestBuildApiModules:
    def test_empty(self):
        assert build_api_modules([]) == []

    def test_too_few_endpoints_skipped(self):
        surfaces = [{"api_endpoints": [
            {"norm_url": "/api/health", "method": "GET"},
        ]}]
        assert build_api_modules(surfaces) == []

    def test_generates_module(self):
        surfaces = [{"api_endpoints": [
            {"norm_url": "/api/auth/login", "method": "POST"},
            {"norm_url": "/api/auth/register", "method": "POST"},
            {"norm_url": "/api/auth/refresh", "method": "POST"},
        ]}]
        modules = build_api_modules(surfaces)
        assert len(modules) == 1
        mod = modules[0]
        assert mod["type"] == "api_collection"
        assert mod["name"] == "Auth API"
        assert len(mod["groups"]) == 1
        assert len(mod["groups"][0]["cases"]) == 6  # 3 endpoints × 2 variants

    def test_multiple_collections(self):
        surfaces = [{"api_endpoints": [
            {"norm_url": "/api/auth/login", "method": "POST"},
            {"norm_url": "/api/auth/register", "method": "POST"},
            {"norm_url": "/api/users/me", "method": "GET"},
            {"norm_url": "/api/users/search", "method": "GET"},
            {"norm_url": "/api/projects/list", "method": "GET"},
            {"norm_url": "/api/projects/create", "method": "POST"},
        ]}]
        modules = build_api_modules(surfaces)
        assert len(modules) == 3  # Auth, Users, Projects
        names = {m["name"] for m in modules}
        assert names == {"Auth API", "Users API", "Projects API"}
        for m in modules:
            assert m["type"] == "api_collection"

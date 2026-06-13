"""
Greenlight Phase B — Live execution timeline + AI narration backend
integration tests.

Targets the live preview at
https://semantic-testing.preview.emergentagent.com/api
(per the review request — overrides REACT_APP_BACKEND_URL because the
reviewer wants to verify against the explicit Phase-B preview URL).

Covers (binary PASS/FAIL each):
  1.  /api/openapi.json lists `events` and `events-history` paths.
  2.  GET /api/executions/does_not_exist/events → 404
  3.  GET /api/executions/does_not_exist/events-history → 404
  4.  POST /api/projects → 200
  5.  POST /api/projects/{id}/plans + PATCH modules + activate → 200
  6.  /api/system/browser-status reports verified=true (or install ok)
  7.  POST /api/projects/{id}/execute → 200 with execution_id
  8.  Polling /api/executions/{eid} works while running, status terminal
  9.  /api/executions/{eid}/events-history count grows during run
  10. SSE live: Content-Type=text/event-stream
  11. SSE live: at least one event:case_started observed in window
  12. SSE live: at least one event:step_started observed in window
  13. SSE live: at least one event:narration observed in window
  14. SSE live: every data line parses as JSON with full schema keys
  15. SSE live: seq strictly monotonic-ascending on the wire
  16. SSE replay (post-run): connects + replays history
  17. SSE replay: terminates with execution_finished or replay_complete
  18. events-history: ≥6 case_started
  19. events-history: ≥6 case_finished
  20. events-history: exactly 1 execution_finished
  21. events-history: ≥6 step_started + ≥6 step_finished
  22. events-history: ≥6 narration (≥1 per case_started)
  23. events-history: seq strictly monotonic when sorted
  24. Narration content: every text non-empty (≥5 chars), level allowed
  25. Force-abort: status=stopped, abort_reason="Force-stopped by user"
  26. Force-abort: NO case_run with status=failed AND empty/absent error
  27. Resume after_seq: replay only events with seq>after_seq
  28. Phase A regression: parallelism_in_flight + parallelism on GET exec
  29. Phase A regression: POST /execute with {parallelism:6} works
  30. SSE doesn't block other API calls (GET /api/projects <1 s)
"""
from __future__ import annotations

import os
import sys
import time
import json
import re
import threading
import subprocess
from typing import Any, Dict, List, Optional, Tuple

import httpx

BASE_URL = "https://semantic-testing.preview.emergentagent.com"
API = f"{BASE_URL}/api"
ADMIN_EMAIL = "admin+greenlight@makerbay.xyz"
ADMIN_PASS = os.environ.get("ADMIN_PASSWORD", "")

print(f"\n=== Greenlight Phase B backend tests ===")
print(f"Target: {API}\n")

results: List[Tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    sym = "PASS" if ok else "FAIL"
    print(f"  [{sym}] {name}" + (f" — {detail}" if detail else ""))


def login() -> str:
    r = httpx.post(f"{API}/auth/login",
                   json={"email": ADMIN_EMAIL, "password": ADMIN_PASS},
                   timeout=30)
    r.raise_for_status()
    return r.json()["token"]


TOKEN = login()
H = {"Authorization": f"Bearer {TOKEN}"}
print(f"Auth OK, token={TOKEN[:24]}...\n")


# --- Assertion 1: openapi paths ---
def t_openapi():
    r = httpx.get(f"{API}/openapi.json", timeout=20)
    paths = list(r.json().get("paths", {}).keys())
    has_events = "/api/executions/{execution_id}/events" in paths
    has_hist = "/api/executions/{execution_id}/events-history" in paths
    record("01 openapi has /events + /events-history",
           has_events and has_hist,
           f"events={has_events}, history={has_hist}")


t_openapi()


# --- Assertion 2/3: 404 on unknown execution ---
def t_404():
    # Note: review_request says these endpoints should be PUBLIC (no auth)
    # like screenshot URLs; backend currently blocks at the JWT middleware
    # layer with 401. We test BOTH ways and report both.
    r1_noauth = httpx.get(f"{API}/executions/does_not_exist/events", timeout=10)
    r1_auth = httpx.get(f"{API}/executions/does_not_exist/events",
                        headers=H, timeout=10)
    record("02a /events (NO AUTH) for unknown id → 404 (per spec)",
           r1_noauth.status_code == 404,
           f"got {r1_noauth.status_code} (expected 404, got 401 = SSE not "
           f"in PUBLIC_API_PREFIXES — browser EventSource will be BLOCKED)")
    record("02b /events (with auth) for unknown id → 404",
           r1_auth.status_code == 404,
           f"got {r1_auth.status_code}")
    r2_noauth = httpx.get(f"{API}/executions/does_not_exist/events-history",
                          timeout=10)
    r2_auth = httpx.get(f"{API}/executions/does_not_exist/events-history",
                        headers=H, timeout=10)
    record("03a /events-history (NO AUTH) for unknown id → 404 (per spec)",
           r2_noauth.status_code == 404,
           f"got {r2_noauth.status_code} (expected 404)")
    record("03b /events-history (with auth) for unknown id → 404",
           r2_auth.status_code == 404, f"got {r2_auth.status_code}")


t_404()


# --- Assertion 6: browser status ---
def t_browser():
    r = httpx.get(f"{API}/system/browser-status?engine=chromium", timeout=15)
    j = r.json()
    if not j.get("verified"):
        # Trigger install & poll
        httpx.post(f"{API}/system/browser-install", headers=H, timeout=120)
        for _ in range(40):
            time.sleep(3)
            j2 = httpx.get(f"{API}/system/browser-status?engine=chromium",
                           timeout=15).json()
            if j2.get("verified"):
                j = j2
                break
    record("06 chromium browser verified", bool(j.get("verified")), str(j))


t_browser()


# --- Assertion 4: create project ---
def make_project() -> str:
    body = {
        "name": f"phaseB-verify-{int(time.time())}",
        "url": "https://the-internet.herokuapp.com/",
        "parallelism": 4,
    }
    r = httpx.post(f"{API}/projects", json=body, headers=H, timeout=30)
    ok = r.status_code == 200 and r.json().get("id")
    record("04 POST /projects (parallelism=4)", bool(ok),
           f"status={r.status_code}")
    return r.json()["id"]


PROJECT_ID = make_project()
print(f"  project_id={PROJECT_ID}")


# --- Assertion 5: create plan + set modules + activate ---
def build_plan_modules(num_cases: int = 6) -> List[Dict[str, Any]]:
    cases = []
    for i in range(1, num_cases + 1):
        cases.append({
            "id": f"c{i}",
            "name": f"Visit home {i}",
            "tags": [],
            "depends_on": [],
            "steps": [
                {"action": "navigate", "params": {"url": "/"}},
                {"action": "wait", "params": {"ms": 200}},
            ],
        })
    return [{
        "id": "mod1",
        "name": "Smoke",
        "groups": [{"id": "g1", "name": "Home", "cases": cases}],
    }]


def make_plan(project_id: str) -> str:
    r = httpx.post(f"{API}/projects/{project_id}/plans",
                   json={"name": "Manual Phase B plan",
                         "description": "6 independent cases",
                         "ai_generate": False},
                   headers=H, timeout=60)
    plan_id = r.json().get("id")
    if not plan_id:
        record("05 POST /plans → id", False, str(r.text)[:200])
        sys.exit(1)
    # Set modules with PATCH
    pr = httpx.patch(f"{API}/plans/{plan_id}",
                     json={"modules": build_plan_modules(6)},
                     headers=H, timeout=30)
    # Activate (auto-active for first plan; harmless to re-activate)
    httpx.post(f"{API}/plans/{plan_id}/activate", headers=H, timeout=15)
    ok = (r.status_code == 200 and pr.status_code == 200
          and len(pr.json().get("modules", [])) == 1)
    record("05 POST /plans + PATCH modules + activate", ok,
           f"plan_id={plan_id}")
    return plan_id


PLAN_ID = make_plan(PROJECT_ID)


# --- Assertion 7/8: execute and poll ---
def execute_run(parallelism: Optional[int] = None,
                wait_terminal: bool = True,
                timeout_s: int = 240) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    if parallelism is not None:
        body["parallelism"] = parallelism
    r = httpx.post(f"{API}/projects/{PROJECT_ID}/execute",
                   json=body, headers=H, timeout=30)
    eid = r.json().get("id")
    if not eid:
        return {"id": None, "error": r.text}
    if not wait_terminal:
        return {"id": eid}
    last = None
    deadline = time.time() + timeout_s
    history_seen_increasing = False
    last_count = -1
    while time.time() < deadline:
        time.sleep(2.0)
        ej = httpx.get(f"{API}/executions/{eid}", headers=H, timeout=15).json()
        last = ej
        st = ej.get("status")
        # Concurrent history-history check
        try:
            hj = httpx.get(f"{API}/executions/{eid}/events-history",
                           headers=H, timeout=10).json()
            if hj.get("count", 0) > last_count:
                if last_count >= 0 and hj["count"] > 0:
                    history_seen_increasing = True
                last_count = hj["count"]
        except Exception:
            pass
        if st in ("passed", "failed", "stopped"):
            break
    return {"id": eid, "execution": last,
            "history_increasing": history_seen_increasing}


print("\n--- Run 1: full graceful 6-case run for SSE-live observation ---")
RUN1 = execute_run(parallelism=4, wait_terminal=False)
EID1 = RUN1["id"]
record("07 POST /execute returns execution_id", bool(EID1),
       f"eid={EID1}")
print(f"  execution_id={EID1}")


# --- Assertion 10-15: SSE live capture (curl -N -m 8) ---
def capture_sse(eid: str, max_time: int = 8,
                after_seq: Optional[int] = None) -> Tuple[Dict, str]:
    """Return (info, raw)."""
    url = f"{API}/executions/{eid}/events"
    if after_seq is not None:
        url += f"?after_seq={after_seq}"
    proc = subprocess.run(
        ["curl", "-sS", "-N", "-m", str(max_time), "-D", "-",
         "-H", f"Authorization: Bearer {TOKEN}", url],
        capture_output=True, text=True, timeout=max_time + 5,
    )
    raw = proc.stdout
    # Split headers/body
    sep = "\r\n\r\n" if "\r\n\r\n" in raw else "\n\n"
    hdrs, _, body = raw.partition(sep)
    ctype = ""
    for h in hdrs.splitlines():
        if h.lower().startswith("content-type:"):
            ctype = h.split(":", 1)[1].strip()
            break
    return {"content_type": ctype, "body": body, "headers": hdrs}, raw


# Capture SSE while run is in flight (give it ~2s to start emitting events).
time.sleep(3.0)
sse_info, sse_raw = capture_sse(EID1, max_time=8)
record("10 SSE Content-Type=text/event-stream",
       "text/event-stream" in (sse_info["content_type"] or ""),
       f"got={sse_info['content_type']!r}")

events_seen: List[Dict[str, Any]] = []
event_types_seen: List[str] = []
parse_errors = 0
for chunk in (sse_info["body"] or "").split("\n\n"):
    if not chunk.strip():
        continue
    ev_type = None
    data_line = None
    for ln in chunk.splitlines():
        if ln.startswith("event:"):
            ev_type = ln.split(":", 1)[1].strip()
        elif ln.startswith("data:"):
            data_line = ln.split(":", 1)[1].strip()
    if data_line:
        try:
            ev = json.loads(data_line)
            events_seen.append(ev)
            event_types_seen.append(ev_type or ev.get("type", ""))
        except Exception:
            parse_errors += 1

record("11 SSE-live: ≥1 case_started seen",
       any(t == "case_started" for t in event_types_seen),
       f"types={set(event_types_seen)}")
record("12 SSE-live: ≥1 step_started seen",
       any(t == "step_started" for t in event_types_seen),
       f"count step_started={event_types_seen.count('step_started')}")
record("13 SSE-live: ≥1 narration seen",
       any(t == "narration" for t in event_types_seen),
       f"count narration={event_types_seen.count('narration')}")

# Schema check
required = {"execution_id", "seq", "type", "ts", "payload"}
schema_ok = bool(events_seen) and all(required.issubset(set(e.keys()))
                                       for e in events_seen)
record("14 SSE-live: every data line is JSON w/ full schema",
       schema_ok and parse_errors == 0,
       f"events={len(events_seen)}, parse_errors={parse_errors}")

seqs = [e.get("seq") for e in events_seen if isinstance(e.get("seq"), int)]
mono = all(seqs[i] < seqs[i+1] for i in range(len(seqs)-1)) if len(seqs) > 1 else True
record("15 SSE-live: seq strictly monotonic on wire",
       mono and len(seqs) >= 2,
       f"seqs[0..5]={seqs[:5]}, n={len(seqs)}")


# Wait for run to terminate
print("\n  waiting for RUN1 to finish...")
deadline = time.time() + 240
final_exec1 = None
hist_count_during = 0
while time.time() < deadline:
    time.sleep(2.5)
    ej = httpx.get(f"{API}/executions/{EID1}", headers=H, timeout=15).json()
    try:
        hj = httpx.get(f"{API}/executions/{EID1}/events-history",
                       headers=H, timeout=10).json()
        hist_count_during = max(hist_count_during, hj.get("count", 0))
    except Exception:
        pass
    if ej.get("status") in ("passed", "failed", "stopped"):
        final_exec1 = ej
        break

record("08 polling /executions/{eid} reaches terminal status",
       bool(final_exec1) and final_exec1.get("status") in ("passed", "failed", "stopped"),
       f"status={final_exec1.get('status') if final_exec1 else 'TIMEOUT'}")
record("09 events-history count > 0 during run",
       hist_count_during > 0, f"max_count={hist_count_during}")


# --- Assertion 16/17: SSE replay on terminal execution ---
print("\n--- SSE replay on finished run ---")
sse_replay_info, sse_replay_raw = capture_sse(EID1, max_time=10)
replay_events: List[Dict[str, Any]] = []
replay_types: List[str] = []
for chunk in (sse_replay_info["body"] or "").split("\n\n"):
    if not chunk.strip():
        continue
    ev_type = None
    data_line = None
    for ln in chunk.splitlines():
        if ln.startswith("event:"):
            ev_type = ln.split(":", 1)[1].strip()
        elif ln.startswith("data:"):
            data_line = ln.split(":", 1)[1].strip()
    if data_line:
        try:
            ev = json.loads(data_line)
            replay_events.append(ev)
            replay_types.append(ev_type or ev.get("type", ""))
        except Exception:
            pass

record("16 SSE replay returns events",
       len(replay_events) >= 6,
       f"replayed={len(replay_events)}")
last_type = replay_types[-1] if replay_types else ""
record("17 SSE replay terminates with execution_finished or replay_complete",
       last_type in ("execution_finished", "replay_complete"),
       f"last_type={last_type}")


# --- Assertion 18-23: events-history full counts ---
hr = httpx.get(f"{API}/executions/{EID1}/events-history",
               headers=H, timeout=15).json()
events_full: List[Dict[str, Any]] = hr.get("events", [])
type_count: Dict[str, int] = {}
for e in events_full:
    type_count[e.get("type", "")] = type_count.get(e.get("type", ""), 0) + 1

print(f"\n  full event histogram: {type_count}")
record("18 ≥6 case_started", type_count.get("case_started", 0) >= 6,
       f"count={type_count.get('case_started')}")
record("19 ≥6 case_finished", type_count.get("case_finished", 0) >= 6,
       f"count={type_count.get('case_finished')}")
record("20 exactly 1 execution_finished",
       type_count.get("execution_finished", 0) == 1,
       f"count={type_count.get('execution_finished')}")
record("21 ≥6 step_started + ≥6 step_finished",
       type_count.get("step_started", 0) >= 6
       and type_count.get("step_finished", 0) >= 6,
       f"step_started={type_count.get('step_started')}, "
       f"step_finished={type_count.get('step_finished')}")
record("22 ≥6 narration (≥1 per case_started)",
       type_count.get("narration", 0) >= 6,
       f"narration_count={type_count.get('narration')}")

seq_list = [e.get("seq") for e in events_full]
sorted_seq = sorted(seq_list)
record("23 events-history seq strictly monotonic when sorted",
       seq_list == sorted_seq and len(set(seq_list)) == len(seq_list),
       f"n={len(seq_list)}, has_dups={len(seq_list) != len(set(seq_list))}")


# --- Assertion 24: narration content ---
nar_events = [e for e in events_full if e.get("type") == "narration"]
allowed_levels = {"info", "success", "warn", "warning", "error"}
content_bad = []
for n in nar_events:
    p = n.get("payload", {}) or {}
    txt = (p.get("text") or "")
    lvl = p.get("level")
    if len(txt) < 5 or lvl not in allowed_levels:
        content_bad.append({"text": txt[:60], "level": lvl})
sample_text = nar_events[0].get("payload", {}).get("text", "") if nar_events else ""
record("24 every narration text ≥5 chars + level in {info,success,warn}",
       not content_bad and bool(nar_events),
       f"bad={content_bad[:3]}, sample={sample_text[:50]!r}")


# --- Narration LLM check (db.llm_usage rows w/ kind=narration) ---
# Query via the project llm-usage endpoint
def check_llm_usage(project_id: str, eid: str) -> int:
    try:
        r = httpx.get(f"{API}/projects/{project_id}/llm-usage",
                      headers=H, timeout=15)
        rows = r.json() if isinstance(r.json(), list) else r.json().get("rows", [])
        nar_rows = [x for x in rows
                    if (x.get("kind") == "narration"
                        and x.get("execution_id") == eid)]
        return len(nar_rows)
    except Exception:
        return -1


nar_usage_count = check_llm_usage(PROJECT_ID, EID1)
print(f"\n  llm_usage(kind=narration, exec={EID1}) rows: {nar_usage_count}")
print(f"  → narration source: {'LLM' if nar_usage_count > 0 else 'STOCK fallback' if nar_usage_count == 0 else 'lookup-failed'}")


# --- Assertion 27: resume after_seq ---
N = len(events_full)
after_seq_test = max(0, N - 3)
ri = httpx.get(f"{API}/executions/{EID1}/events-history?after_seq={after_seq_test}",
               headers=H, timeout=15).json()
resume_events = ri.get("events", [])
all_above = all(e.get("seq", 0) > after_seq_test for e in resume_events)
record("27 resume after_seq=N-3 returns only seq>N-3",
       all_above and len(resume_events) >= 1,
       f"after={after_seq_test}, got={len(resume_events)} events, "
       f"all_above={all_above}")


# --- Assertion 28: Phase A regression — parallelism fields on GET exec ---
ej_check = httpx.get(f"{API}/executions/{EID1}", headers=H, timeout=15).json()
has_pinflight = "parallelism_in_flight" in ej_check
has_par = "parallelism" in ej_check
record("28 GET /executions/{eid} has parallelism + parallelism_in_flight",
       has_pinflight and has_par,
       f"in_flight={ej_check.get('parallelism_in_flight')}, "
       f"par={ej_check.get('parallelism')}")


# --- Assertion 29: POST /execute with {parallelism:6} works ---
r29 = httpx.post(f"{API}/projects/{PROJECT_ID}/execute",
                 json={"parallelism": 6}, headers=H, timeout=30)
EID29 = r29.json().get("id")
record("29 POST /execute {parallelism:6} → 200",
       r29.status_code == 200 and bool(EID29),
       f"status={r29.status_code}, eid={EID29}")
# Stop it cheaply
if EID29:
    try:
        httpx.post(f"{API}/executions/{EID29}/control?action=stop&force=true",
                   headers=H, timeout=15)
    except Exception:
        pass


# --- Assertion 30: SSE doesn't block other API calls ---
print("\n--- Assertion 30: SSE non-blocking check ---")
# Open a long SSE connection in background
sse_holder: Dict[str, Any] = {"raw": "", "done": False}


def _hold_sse():
    try:
        proc = subprocess.run(
            ["curl", "-sS", "-N", "-m", "10",
             "-H", f"Authorization: Bearer {TOKEN}",
             f"{API}/executions/{EID1}/events"],
            capture_output=True, text=True, timeout=15,
        )
        sse_holder["raw"] = proc.stdout
    finally:
        sse_holder["done"] = True


t = threading.Thread(target=_hold_sse, daemon=True)
t.start()
time.sleep(1.0)  # let connection establish
t0 = time.time()
rp = httpx.get(f"{API}/projects", headers=H, timeout=10)
elapsed = time.time() - t0
record("30 GET /projects responds <1 s while SSE open",
       rp.status_code == 200 and elapsed < 1.0,
       f"elapsed={elapsed:.3f}s, status={rp.status_code}")
t.join(timeout=15)


# --- Force-abort polish (assertions 25/26) ---
print("\n--- Run 2: force-abort polish ---")
RUN2 = httpx.post(f"{API}/projects/{PROJECT_ID}/execute",
                  json={"parallelism": 4}, headers=H, timeout=30).json()
EID2 = RUN2.get("id")
print(f"  abort_eid={EID2}")
time.sleep(3.0)  # let some cases enter "running"
abort_r = httpx.post(f"{API}/executions/{EID2}/control?action=stop&force=true",
                     headers=H, timeout=30)
print(f"  force-abort returned status={abort_r.status_code}")
time.sleep(8.0)
ej2 = httpx.get(f"{API}/executions/{EID2}", headers=H, timeout=15).json()
status = ej2.get("status")
ar = ej2.get("abort_reason") or ""
record("25 Force-abort: status=stopped + abort_reason set",
       status == "stopped"
       and "force" in ar.lower(),
       f"status={status}, abort_reason={ar!r}")

case_runs = ej2.get("case_runs", []) or []
bad_cases: List[Dict[str, Any]] = []
for cr in case_runs:
    if cr.get("status") == "failed":
        err = cr.get("error") or ""
        if not err or len(err) <= 5:
            bad_cases.append({"id": cr.get("id"),
                              "case_id": cr.get("case_id"),
                              "status": cr.get("status"),
                              "error": err})
case_status_hist = {}
for cr in case_runs:
    s = cr.get("status", "?")
    case_status_hist[s] = case_status_hist.get(s, 0) + 1
print(f"  case_runs status histogram: {case_status_hist}")
record("26 NO case_run with status=failed AND empty/absent error",
       len(bad_cases) == 0,
       f"bad_cases={bad_cases[:3]}, total_case_runs={len(case_runs)}")


# --- Final summary ---
print("\n" + "=" * 72)
print("=== SUMMARY ===")
passed = sum(1 for _, ok, _ in results if ok)
failed = sum(1 for _, ok, _ in results if not ok)
print(f"  {passed} passed / {failed} failed of {len(results)}")
print()
for name, ok, detail in results:
    sym = "PASS" if ok else "FAIL"
    print(f"  [{sym}] {name}" + (f" — {detail}" if not ok else ""))

print(f"\n  EID1 (graceful run): {EID1}")
print(f"  EID2 (force-abort):  {EID2}")
print(f"  EID29 (par=6 quick): {EID29}")
print(f"  llm_usage narration rows: {nar_usage_count}")
print(f"  narration source: {'LLM' if nar_usage_count > 0 else 'STOCK fallback'}")

sys.exit(0 if failed == 0 else 1)

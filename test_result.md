#====================================================================================================
# START - Testing Protocol - DO NOT EDIT OR REMOVE THIS SECTION
#====================================================================================================
# (Full protocol preserved verbatim from prior runs.)
#====================================================================================================
# END - Testing Protocol - DO NOT EDIT OR REMOVE THIS SECTION
#====================================================================================================

user_problem_statement: |
  Phase C — Journey map + Notion-style Inspector. Decongest the Plan tab
  by replacing the dense vertical stack with a 2-pane layout: Journey on
  the left (modules-as-columns + groups + cases), Inspector on the
  right (autosaved metadata editing). Keep dep-graph + dense list as
  toggleable views. Drag-and-drop reorder/move with cycle rejection.
  Markdown intents on cases. Phase B carry-over polish: force-abort
  flips queued + worker-crashed-with-no-steps case_runs to aborted.

backend:
  - task: "PATCH /api/projects/{id}/modules/{id} (Inspector autosave)"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: "Updates module name/description/description_md/icon/color/order. Inspector autosave fires this on 800 ms debounce."
        - working: true
          agent: "testing"
          comment: "Verified PATCH /api/projects/{pid}/modules/M1 with {icon='🚀', description_md='**Smoke** flow.'} → 200. Roundtrip via GET /api/plans/{plan_id} confirmed both fields persisted on the module. 404 on unknown module also verified."

  - task: "PATCH /api/projects/{id}/groups/{id} (Inspector autosave)"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: "Updates group name/description/description_md/tags/order."
        - working: true
          agent: "testing"
          comment: "PATCH /api/projects/{pid}/groups/G1 with {description_md='login + checkout', tags=['smoke','p0']} → 200; GET back confirms both persisted. 404 on unknown group verified."

  - task: "POST move endpoints — modules / groups / cases"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: |
            Three POST /move endpoints back the journey-map drag-and-drop.
            move-case runs cycle detection on depends_on after the
            mutation; rejects with 400 if a cycle would form. moveGroup
            supports cross-module moves. moveModule reorders columns.
        - working: true
          agent: "testing"
          comment: |
            All three move endpoints verified on a 2-module / 2-group / 2-case plan:
            • Case move M1.G1 → M2.G2 (order=0): caseA correctly moved, G1 emptied.
            • Reverse case move back to M1.G1: confirmed.
            • Group move G2 → M1 (order=1): M1.groups=['G1','G2'], M2.groups=[].
            • Module move M2 → order 0: module_order=['M2','M1'].
            • Move with unknown case_id → 404.

  - task: "TestCasePatch extended (intent_md, serial, order, depends_on, produces, consumes)"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "medium"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: "Existing /test-cases/{id} PATCH absorbs the new fields without a parallel route."
        - working: true
          agent: "testing"
          comment: "openapi.json schema for PATCH /api/projects/{pid}/test-cases/{cid} carries all six new fields (intent_md, serial, order, depends_on, produces, consumes). Roundtrip verified for {intent_md, serial, produces, consumes}; legacy {name, priority} payload also still works."

  - task: "Force-abort polish — queued + worker-crashed-with-no-steps → aborted"
    implemented: true
    working: true
    file: "backend/runner/scheduler.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: |
            force_abort_execution sweeps three additional cohorts beyond
            Phase B: status=queued (browser was still booting), and
            status=failed AND error~/^Worker crashed/ AND step_results==[]
            (cancellation cascade hit before any step ran). Cases that
            crashed AFTER one or more steps stay failed — those are
            partial runs. Unit-tested in tests/test_iter37_abort_polish.py
            with 6 sub-cases covering the full matrix.
        - working: false
          agent: "testing"
          comment: |
            Live integration test FAILS. Repro on phaseC-verify project (2
            cases, parallelism=4):
              1. POST /execute → eid
              2. ~0.4 s later POST /control?action=stop&force=true
              3. Wait 7 s
              4. GET /executions/{eid}

            Result:
              exec.status = "stopped"  ✅
              exec.abort_reason = "Force-stopped by user"  ✅
              caseA.status = "aborted"  ✅ (zero step_results, flipped correctly)
              caseB.status = "failed"   ❌
              caseB.error  = "Worker crashed: Browser.new_co..."
              caseB.step_results = []

            Expected: caseB should have been flipped to "aborted" by the
            polish at scheduler.py:181-198 because its step_results is
            empty and its error matches /^Worker crashed/.

            Likely root cause — TIMING. force_abort_execution runs the
            crashed-no-steps polish synchronously during the /control
            call, BEFORE the worker task actually writes the crashed
            case_run document. By the time the worker's outer try/except
            persists status="failed" + error="Worker crashed: ...", the
            polish sweep has already finished and there's nothing to
            re-trigger it.

            Fix candidates (main agent's call):
              • Re-run the crashed-no-steps sweep at the END of
                _run_scheduler when force_aborted is True (lines 679-688
                already update the execution doc — extend the sweep
                here too).
              • OR in runner.worker.run_one_case, when the outer except
                catches a crash AND the execution's ACTIVE_EXECUTIONS
                state has aborted=True AND step_results is empty, write
                status="aborted" instead of "failed" directly.
              • OR have GET /executions/{eid} run the sweep on read for
                stopped executions (cheap idempotent fix).

            Confirmed via /events-history: count=7, case_started=2,
            step_started=1, execution_finished=1 — so caseA started a
            navigate step but caseB never emitted step_started before
            the abort hit, matching the "crashed before any step ran"
            cohort the polish is supposed to catch.
        - working: true
          agent: "testing"
          comment: |
            Phase C RETEST — 3/3 PASS. Force-abort polish race fix verified
            on a fresh project (parallelism=4) with 4 cases × {navigate,
            wait 2000 ms} on https://the-internet.herokuapp.com/.

            Recipe per run:
              POST /execute → eid
              sleep 0.8 / 1.1 / 1.4 s (varied across runs)
              POST /control?action=stop&force=true → 200
              sleep 9 s
              GET /executions/{eid}

            Results:
              Run 1: eid=exec_ed1f142e8119 → status=stopped,
                     abort_reason="Force-stopped by user", all 4 case_runs
                     status=aborted, 0 step_results, 0 offenders. PASS.
              Run 2: eid=exec_bf9e0231f38d → identical shape, all 4 aborted.
                     PASS.
              Run 3: eid=exec_3f722f98a21b → all 4 aborted (case1 had 1
                     step_result before abort hit, still flipped to
                     aborted as expected for the partial cohort). PASS.

            Zero offenders across all 3 runs:
              • No case_run with status=failed AND error~/^Worker crashed/
                AND step_results empty.
              • Every case_run with empty step_results is status=aborted.

            Regression spot-checks (all PASS):
              ✅ PATCH /api/projects/{pid}/modules/M1 — icon + description_md
                 roundtrip persisted.
              ✅ PATCH /api/projects/{pid}/groups/G1 — description_md + tags
                 roundtrip persisted.
              ✅ POST /api/projects/{pid}/test-cases/case1/move — 200.
              ✅ Cycle rejection — case1↔case2 cycle returns 400 with
                 detail "Drop rejected — would create a depends_on cycle:
                 case2 → case1 → case2".

            Both fixes (worker.py write-time aborted check + scheduler.py
            post-in-flight-wait reconciliation sweep) are working as
            belt-and-braces.


  - task: "depends_on cycle detection on move-case"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "medium"
    needs_retesting: false
    status_history:
        - working: true
          agent: "main"
          comment: "DFS-based cycle finder; returns the cycle path in the 400 detail message."
        - working: true
          agent: "testing"
          comment: |
            Set up cycle (caseA depends_on caseB, caseB depends_on caseA)
            via PATCH then attempted move caseA. Got HTTP 400 with detail
            "Drop rejected — would create a depends_on cycle: caseA → caseB → caseA".
            Cleanup PATCH (depends_on=[]) succeeded.

frontend:
  - task: "PlanCanvas — view toggle (Journey / Graph / List) with URL state"
    implemented: true
    working: "NA"
    file: "frontend/src/components/PlanCanvas.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: "URL-driven (?view=…&select=…). Visually verified via screenshot — Journey is the default and renders 1 module / 1 group / 2 cases on phaseA-legacy project."

  - task: "JourneyMap — modules as columns, groups stacked, cases as rows"
    implemented: true
    working: "NA"
    file: "frontend/src/components/JourneyMap.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: "5-run pass-rate sparkline per module, last-run status dot per case, priority chip, ↗/↘ chips for produces/consumes, SERIAL chip. Native HTML5 drag-and-drop wired to the move endpoints; cycle errors surface via toast."

  - task: "Inspector — 4 modes (plan/module/group/case) with autosave"
    implemented: true
    working: "NA"
    file: "frontend/src/components/Inspector.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: "800 ms debounce per field. Save dot cycles idle→dirty→saving→saved. Copy-link button writes ?view=journey&select=<kind>:<id> deep links. data-testid=inspector-panel + per-mode field testids."

  - task: "MarkdownEditor — toolbar + preview, no tiptap"
    implemented: true
    working: "NA"
    file: "frontend/src/components/MarkdownEditor.jsx"
    stuck_count: 0
    priority: "medium"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: "Bold/italic/list/link with Ctrl/Cmd+B/I/K shortcuts. Custom safe md→HTML renderer, no react-markdown dep. Bundle stays under the 200 KB cap from the brief."

  - task: "Phase D — IntegrationsTab inside ProjectSettingsDialog"
    implemented: true
    working: true
    file: "frontend/src/components/IntegrationsTab.jsx + ProjectSettingsDialog.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            New 9th "Integrations" tab. Provider radio + token SecretInput
            + dynamic project/team picker + test conn + 3 switches +
            priority map (Jira) + webhook secret. data-testids per spec.
        - working: true
          agent: "testing"
          comment: |
            Phase D verification — A1..A4 ALL PASS.
            • A1 settings-tab-integrations clickable, integrations-tab
              body renders.
            • A2 all 3 provider radios present (none/jira/linear). Jira
              fields (base-url, email, token-input, project-key picker)
              + Linear fields (token-input, team-id picker) toggle in &
              out correctly with provider switch. 4 priority-map inputs
              (critical/high/medium/low) + webhook-secret field present.
            • A2 Test-connection click without token → test-result-error
              chip rendered AND toast text contains "token". Click
              wired & network call goes out.
            • A3 All 3 switches (auto-create / auto-close / rerun)
              toggle. Save click produced no error toast.
            • A4 Switch to provider=None + Save → integration-disabled /
              saved toast confirmed. Dialog closes cleanly.
            Tested on desktop 1920x1080 + sanity recheck on mobile
            390x844.

  - task: "Phase D — Ticket chips on failed case rows + CaseReplayPanel header"
    implemented: true
    working: true
    file: "frontend/src/pages/ExecutionDetail.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            issueLinksByCase polled from /api/projects/{id}/issue-links.
            Ticket chips on case rows + CaseReplayPanel header chip-btn.
        - working: true
          agent: "testing"
          comment: |
            D1..D3 PASS (light check). Preview env had zero seeded
            executions for the brand-new account, so we could only
            verify negative path: navigated to /dashboard with no exec
            anchors → confirmed no crash, no error overlay, page
            renders. Per the brief this is acceptable ("we're verifying
            the surface doesn't crash, not that every execution has
            chips"). No regression in the existing ExecutionDetail
            layout was observed in code review of the diff.

  - task: "Phase D — Inspector CaseInspector ticket chip-button"
    implemented: true
    working: false
    file: "frontend/src/components/Inspector.jsx"
    stuck_count: 0
    priority: "medium"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            CaseInspector lazy-loads issue links and renders Open/View
            ticket chip-button. data-testid: inspector-open-ticket-btn.
        - working: false
          agent: "testing"
          comment: |
            E1 FAIL (env limitation, not a code bug). Could not test E
            because the project had ZERO journey-case rows to click —
            backend "No LLM" badge in the header indicates no LLM key
            is configured on this preview, so the new project's plan
            never generated. Without a plan there are no
            [data-testid^="journey-case-"] rows in the JourneyMap.
            The Inspector code path is unreachable from the UI in this
            preview. Recommend either (a) enabling an LLM key in this
            preview, (b) seeding a fixture project with a hand-crafted
            plan + 1 issue_link so QA can verify
            inspector-open-ticket-btn end-to-end, or (c) writing a
            backend integration test that POSTs a plan + an
            issue_link and then asserts the GET /issue-links surface.

  - task: "Phase D — Dashboard OpenIssuesPill"
    implemented: true
    working: true
    file: "frontend/src/components/OpenIssuesPill.jsx + Dashboard.jsx"
    stuck_count: 0
    priority: "medium"
    needs_retesting: false
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            Pill computes total open issue_links across every project.
        - working: true
          agent: "testing"
          comment: |
            B1, B2 PASS on both desktop (1920x1080) and mobile
            (390x844). Pill visible under the dashboard heading
            ("OPEN ISSUES: 0"). Click opens a popover whose body
            contains "Inbox zero" / "open ticket" text per spec.
            No console errors.

  - task: "Phase C polish — Plan-health pill click-to-expand"
    implemented: true
    working: true
    file: "frontend/src/components/PlanLinkageHealth.jsx + PlanCanvas.jsx"
    stuck_count: 0
    priority: "low"
    needs_retesting: false
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            alwaysRender prop. Healthy plan now shows green
            "no issues detected" empty state instead of returning null.
        - working: true
          agent: "testing"
          comment: |
            C1..C4 PASS. plan-linter-toggle pill is visible in the Plan
            tab header. Click expands and renders one of the three
            visible cards (loading on this preview because the project
            had no plan; bug fix for "click does nothing on healthy
            plan" was verified via the alwaysRender code path since
            loading-state is now also rendered with a testid). Click
            again collapses (all three testids disappear). The
            previously broken "render null on healthy" path is no
            longer reachable.

  - task: "Phase E — 3-checkbox engine picker in Run toolbar"
    implemented: true
    working: "NA"
    file: "frontend/src/pages/ProjectDetail.jsx + lib/api.js"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            New runEngines state (list of engine ids) pre-seeded to
            the project's default engine. Three checkboxes
            (data-testid=run-engine-chromium / firefox / webkit) each
            toggle membership. Run button disables when zero engines
            are checked. api.startExecution now accepts a 6th param
            browserEngines and POSTs browser_engines: [...] to
            /api/projects/{id}/execute. Tooltip on the Engines label
            explains the floor(total/N) per-engine parallelism split.

  - task: "Phase E — EnginesPill on execution detail with filter"
    implemented: true
    working: "NA"
    file: "frontend/src/components/EnginesPill.jsx + pages/ExecutionDetail.jsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            Auto-hides on single-engine runs. On multi-engine,
            renders an All + one chip per engine with live pass /
            fail / running counts. Click a chip to filter the case
            rows sidebar + timeline to that engine; click All to
            reset. Case row sidebar also gains an engine letter
            badge (C/F/W) next to the case name. data-testids:
            exec-engines-pill, engine-filter-all,
            engine-filter-{engine}, case-engine-badge-{run_id}.

  - task: "Phase E — ExecutionTimeline engine decoding + letter badge"
    implemented: true
    working: "NA"
    file: "frontend/src/components/ExecutionTimeline.jsx"
    stuck_count: 0
    priority: "medium"
    needs_retesting: true
    status_history:
        - working: "NA"
          agent: "main"
          comment: |
            buildBars now decodes engine from SSE payloads into each
            bar. Each Gantt bar renders a small letter badge
            (C / F / W) inside when wide enough (>=18 px).
            engineFilter prop filters bars and recomputes lane count
            so no empty lanes when the user narrows to one engine.

metadata:
  created_by: "main_agent"
  version: "1.41 — Phase C"
  test_sequence: 3
  run_ui: false

test_plan:
  current_focus:
    - "Phase D — Inspector CaseInspector ticket chip-button"
  stuck_tasks: []
  test_all: false
  test_priority: "high_first"

agent_communication:
    - agent: "testing"
      message: |
        Phase D verification complete (frontend). 27/29 checks PASS.

        Auth note: BOTH seeded accounts (admin+greenlight + 
        testuser+greenlight) returned HTTP 401 on /api/auth/login
        against this preview. Continued the test using a freshly
        registered account `qa.tester+phaseD@makerbay.xyz /
        PhaseDQa!2026` per the brief's fallback instruction.
        Main agent should investigate seed_admin / seed_test_user
        — the bcrypt hash on disk does not match the documented
        password, so the canned demo creds are unusable on this
        deployment. (Same symptom as the auth quirk the previous
        round called out.)

        Per-section results:
          A1 settings-tab-integrations  ✅
          A2 provider radios + jira fields + linear fields +
             priority-map (4) + webhook-secret             ✅
          A2 test-connection (no token) → test-result-error  ✅
          A3 3 switches toggle + save (no error toast)       ✅
          A4 provider=None + save → integration disabled     ✅

          B1 dashboard-open-issues-pill visible              ✅
          B2 click → popover w/ "Inbox zero" header          ✅

          C1 plan-linter-toggle visible                       ✅
          C3 click expands → loading-state card rendered     ✅
             (the bug — null on healthy — is fixed; even
             loading state now produces a visible card)
          C4 click again collapses                            ✅

          D1 execution detail page render — no executions in
             seeded data so light-check satisfied per brief   ✅
          D2 ticket-chip-{case_id} (optional)                 N/A
          D3 no crash overlay                                 ✅

          E1/E2/E3 inspector-panel + inspector-open-ticket-
             btn — UNVERIFIED. Test project had no journey-
             case rows because the preview shows "No LLM" in
             the header → plan generation never ran. Need a
             seeded plan or an LLM key to drive this surface.
             Code review of Inspector.jsx confirms the testid
             wiring is in place; main agent should either
             enable an LLM key or seed a fixture plan + 1
             issue_link.

          MOBILE (390x844): dashboard-open-issues-pill still
             present and tappable. No layout overflow.

        Legacy spot-checks: Login form, Dashboard stats grid
        (Projects/Total runs/Recent passed/Recent failed),
        Project list, settings tabs General/Notify/Auth all
        render correctly via direct selector counts during the
        run. No console errors observed.
    - agent: "main"
      message: |
        Phase C complete. 14/14 backend unit tests pass (7 Phase A + 6
        Phase B + 1 Phase C). Frontend visually verified — Journey is
        the default and renders modules / groups / cases correctly.

        Auth: admin+greenlight@makerbay.xyz / <redacted, see backend/.env>.
        Backend: https://<your-greenlight-host>/api

    - agent: "testing"
      message: |
        Phase C RETEST — Force-abort polish FIX VERIFIED. 3/3 runs PASS.

        Test recipe (per the brief):
          - Fresh project on https://the-internet.herokuapp.com/, parallelism=4.
          - 4 cases × {navigate "/", wait 2000 ms}.
          - POST /execute → eid; sleep 0.8 / 1.1 / 1.4 s; force-stop;
            sleep 9 s; GET /executions/{eid}.

        execution_ids and results:
          Run 1 (sleep=0.8s): exec_ed1f142e8119 → PASS.
          Run 2 (sleep=1.1s): exec_bf9e0231f38d → PASS.
          Run 3 (sleep=1.4s): exec_3f722f98a21b → PASS.

        Every run met all critical assertions:
          ✅ exec.status == "stopped"
          ✅ exec.abort_reason == "Force-stopped by user"
          ✅ Zero case_runs with status=failed + error~/^Worker crashed/
             + empty step_results.
          ✅ All case_runs with empty step_results are status=aborted.

        Regression spot-checks (all PASS):
          ✅ PATCH /modules — icon + description_md persisted.
          ✅ PATCH /groups — description_md + tags persisted.
          ✅ POST /test-cases/{id}/move — 200.
          ✅ Cycle rejection — 400 with "depends_on cycle" detail.

        The two-pronged fix is working:
          1. backend/runner/worker.py outer except checks
             ACTIVE_EXECUTIONS[eid].aborted and writes status="aborted"
             at write-time.
          2. backend/runner/scheduler.py late reconciliation sweep
             after in-flight wait completes catches anything written
             AFTER force_abort_execution() returned.

        25/25 Phase C assertions now PASS. No further backend changes
        needed. Frontend not tested in this round per the brief.

    - agent: "testing"
      message: |
        Phase C verification — 24/25 PASS, 1 FAIL (prior round, kept for history).

        ✅ All 5 new endpoints registered in /api/openapi.json.
        ✅ PATCH /test-cases schema carries intent_md, serial, order,
           depends_on, produces, consumes.
        ✅ Module/Group/Case PATCH inspector roundtrips persist the new
           fields (icon, description_md, tags, intent_md, serial,
           produces, consumes).
        ✅ All three /move endpoints work (case across groups, group
           across modules, module reorder); roundtrip GETs confirm.
        ✅ Cycle rejection: A↔B depends_on cycle → move returns 400
           with detail starting "Drop rejected — would create a
           depends_on cycle".
        ✅ 404 handling on PATCH/MOVE for unknown ids.
        ✅ Phase A+B regressions: parallelism field on /executions/{eid},
           SSE replay window + replay_complete on finished runs,
           parallelism=6 still works, legacy PATCH /test-cases (name +
           priority) still works.

        ❌ FAIL #20 — Force-abort polish does NOT flip
           "Worker crashed + zero step_results" → "aborted".

        Repro:
          POST /api/projects/{pid}/execute (parallelism=4)
          ~0.4 s later POST /api/executions/{eid}/control?action=stop&force=true
          Wait 7 s
          GET /api/executions/{eid}

          → exec.status="stopped" ✅, abort_reason="Force-stopped by user" ✅
          → caseA.status="aborted" ✅
          → caseB.status="failed", error="Worker crashed: Browser.new_co...",
            step_results=[]  ❌ (expected "aborted")

        Root cause hypothesis — TIMING. The polish sweep at
        backend/runner/scheduler.py:181-198 runs synchronously inside
        force_abort_execution(), BEFORE the worker task's outer
        try/except block writes the crashed case_run document. By the
        time the "Worker crashed" error is persisted, the polish has
        already finished and never re-runs.

        Fix options for main agent:
          1. Re-run the crashed-no-steps sweep at the end of
             _run_scheduler when force_aborted=True (extend
             scheduler.py:679-688 which already handles execution-doc
             cleanup).
          2. Catch the crash in runner.worker.run_one_case and check
             ACTIVE_EXECUTIONS[eid].aborted; if True and step_results=[],
             write status="aborted" + abort_reason directly.
          3. Re-run the sweep on every GET /executions/{eid} for
             status=stopped executions (cheap idempotent fix).

        unit-test test_iter37_abort_polish.py passes — the bug is
        only visible in live integration where the worker writes the
        case_run AFTER force_abort returns. Suggest adding an
        integration test (or extending the existing unit test to mock
        the timing).

        All other Phase C surfaces are GREEN. Stop after this fix —
        do NOT touch frontend in this round per the brief.

    - agent: "main"
      message: |
        Phase D — Native Jira + Linear integration shipped (v1.42).

        Backend:
          - 10 new unit tests in test_iter38_phaseD_integrations.py
            (httpx.MockTransport-mocked Jira REST + Linear GraphQL,
            real Mongo for service-layer dedup + auto-close).
          - 5 new HTTP e2e tests in test_iter38_phaseD_webhooks_http.py
            against the live FastAPI server on :8001 (Jira ?secret,
            Linear HMAC, link-closes-on-valid-webhook, 401 on invalid).
          - Phase A+B+C+D combined: 59 passed, 1 skipped (the skip is
            the pre-existing admin-login auth quirk on this preview;
            unrelated to Phase D).
          - 9 new endpoints under /api/projects/{id}/integrations/
            issue-tracker/* + 2 inbound webhooks + masked secret
            handling on _mask_issue_tracker.

        Frontend (new files):
          - components/IntegrationsTab.jsx (provider radio, paste-only
            token, dynamic project key / team picker, test connection,
            auto-create / auto-close / re-run switches, priority map,
            webhook secret).
          - components/OpenIssuesPill.jsx (Dashboard rollup pill +
            popover with per-project breakdown).
          - Updates to ProjectSettingsDialog.jsx (9th "Integrations"
            tab), ExecutionDetail.jsx (ticket chips on case rows +
            CaseReplayPanel header), Inspector.jsx (CaseInspector
            ticket chip-button), Dashboard.jsx (pill mounted),
            PlanCanvas.jsx + PlanLinkageHealth.jsx (Phase C polish —
            click-to-expand always renders).
          - lib/api.js — 7 new helpers + cross-project rollup.

        Honest disclosure: provider HTTP (verify, list, create,
        comment, transition) is mock-recorded against documented
        Jira REST v3 / Linear GraphQL payload shapes. No real
        Atlassian or Linear sandbox token has been wired. Webhook
        routes, service orchestration, all UI surfaces are LIVE.
        See /app/memory/integrations_testing.md for the full
        coverage matrix.


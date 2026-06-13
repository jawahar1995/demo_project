# Greenlight Monolithic Files Refactoring Plan

**Date:** May 25, 2026  
**Status:** Awaiting Approval  
**Risk Level:** High (10,000+ lines, no test baseline available)

---

## Executive Summary

This document outlines the plan to refactor three monolithic files:
- `server.py` (6,213 lines)
- `test_runner.py` (2,209 lines)
- `plan_orchestrator.py` (1,906 lines)

**Total:** ~10,300 lines to be reorganized into a modular structure.

**Goal:** Improve maintainability, reduce cognitive load, and enable parallel development without breaking existing functionality.

---

## Current State Analysis

### Why Tests Can't Run
The test suite (52 files, 353 tests) requires dependencies not installed in the current environment:
- `python-dotenv`
- `pymongo` / `motor`
- `playwright`
- Various other packages from `requirements.txt`

**Impact:** We cannot establish a test baseline before refactoring. This increases risk significantly.

### Code Structure Analysis

#### server.py (6,213 lines)
**Current organization:**
- Lines 0-100: Imports, Windows asyncio fix, FastAPI app setup, database connection
- Lines 100-300: Custom Swagger UI (HTML/JS embedded)
- Lines 300-600: Pydantic models (~20 models: ProjectIn, ProjectUpdate, EnvironmentIn, etc.)
- Lines 600-800: Utility functions (now_iso, new_id, _case_count, _mask_project, etc.)
- Lines 800-2500: Project routes (CRUD, environments, auth verification, integrations)
- Lines 2500-4000: Execution routes (start, control, bulk operations, exports)
- Lines 4000-5000: Plan routes (generate, update, delete, smoke plans)
- Lines 5000-5500: Analytics routes (LLM usage, changelog, user prefs)
- Lines 5500-6000: Auth routes (verification, discovery)
- Lines 6000-6213: System routes (health, SEO, websockets, startup/shutdown)

**Identified models:**
- ProjectIn, ProjectUpdate, SettingsIn, TestCasePatch
- ModuleMoveBody, TestCaseRegenerate, TestCaseApply, ClusterFix
- DiscoverIn, EnvironmentIn, EnvironmentUpdate
- ExecutionBulkDelete, ExecutionBulkArchive, UserPrefsIn
- IssueTrackerConfigIn

**Identified route groups:**
1. Projects (list, create, update, delete, environments, auth, integrations)
2. Executions (start, control, bulk-archive, bulk-delete, export)
3. Plans (generate, update, delete, smoke)
4. Analytics (LLM usage, changelog)
5. Auth (verification, discovery)
6. System (health, SEO, websockets)

#### test_runner.py (2,209 lines)
**Current organization:**
- Lines 0-100: Imports, variable substitution, helper functions
- Lines 100-700: Main execute_test_plan (delegates to runner.scheduler)
- Lines 700-1000: Notification logic, control reading, semantic recovery
- Lines 1000-1500: Case execution, step execution loop
- Lines 1500-2209: Step handlers (capture, visual assertions, API calls, semantic actions)

**Logical groupings:**
- Executor: Main execution orchestration
- Steps: Step-by-step execution logic
- Capture: Capture step implementation
- Recovery: Self-healing and semantic recovery
- Notifications: Stuck threshold alerts

#### plan_orchestrator.py (1,906 lines)
**Current organization:**
- Lines 0-100: Documentation, HTML fetching utilities
- Lines 100-500: Phase 1 - Inventory (HTML parsing)
- Lines 500-1000: Phase 2 - Page understanding (LLM summarization)
- Lines 1000-1500: Phase 3 - Test area identification
- Lines 1500-1906: Phase 4 - Case generation and finalization

**Logical groupings:**
- Inventory: HTML parsing and element counting
- Understanding: LLM-based page summarization
- Areas: Test area identification
- Generation: Parallel case generation
- Finalize: Assembly and linting

---

## Proposed Structure

### New Directory Layout
```
backend/
├── server.py (slimmed to ~500 lines: app setup + router includes)
├── models/
│   ├── __init__.py
│   └── schemas.py (all Pydantic models, ~300 lines)
├── utils/
│   ├── __init__.py
│   └── helpers.py (utility functions, ~200 lines)
├── routes/
│   ├── __init__.py
│   ├── projects.py (~1,200 lines)
│   ├── executions.py (~1,000 lines)
│   ├── plans.py (~800 lines)
│   ├── analytics.py (~400 lines)
│   ├── auth.py (~300 lines)
│   └── system.py (~400 lines)
├── runner/ (already exists)
│   ├── __init__.py
│   ├── executor.py (~600 lines, extracted from test_runner)
│   ├── steps.py (~800 lines, extracted from test_runner)
│   ├── capture.py (~400 lines, extracted from test_runner)
│   └── recovery.py (~400 lines, extracted from test_runner)
└── orchestrator/
    ├── __init__.py
    ├── inventory.py (~400 lines)
    ├── understanding.py (~400 lines)
    ├── areas.py (~400 lines)
    ├── generation.py (~400 lines)
    └── finalize.py (~300 lines)
```

### Refactoring Strategy

**Phase 1: Extract Models (Low Risk)**
- Create `models/schemas.py`
- Move all Pydantic models from server.py
- Import back into server.py for backward compatibility
- **Verification:** Manual inspection, no runtime changes

**Phase 2: Extract Utilities (Low Risk)**
- Create `utils/helpers.py`
- Move utility functions (now_iso, new_id, _mask_project, etc.)
- Import back into server.py
- **Verification:** Manual inspection, no runtime changes

**Phase 3: Extract Routes (Medium Risk)**
- Create `routes/` directory with domain-specific routers
- Move routes one group at a time:
  1. System routes (health, SEO, websockets)
  2. Analytics routes (LLM usage, changelog)
  3. Auth routes (verification, discovery)
  4. Plans routes (generate, update, delete)
  5. Executions routes (start, control, bulk)
  6. Projects routes (CRUD, environments, integrations)
- Include routers in server.py
- **Verification:** Manual testing of each endpoint group

**Phase 4: Extract test_runner (Medium Risk)**
- Create new files in `runner/` directory
- Extract logical groupings
- Maintain backward compatibility via re-exports
- **Verification:** Manual inspection, dependency on existing runner/ structure

**Phase 5: Extract plan_orchestrator (Medium Risk)**
- Create `orchestrator/` directory
- Extract by phase
- Maintain backward compatibility via re-exports
- **Verification:** Manual inspection

---

## Risk Assessment

### High-Risk Factors
1. **No test baseline** - Can't verify refactoring doesn't break functionality
2. **Complex dependencies** - Routes share database connections, middleware, helpers
3. **Circular imports** - Risk of creating import cycles during extraction
4. **Hidden state** - Global variables (db, app) used throughout
5. **Production code** - Any breakage affects live users

### Mitigation Strategies
1. **Incremental extraction** - One small piece at a time
2. **Backward compatibility** - Re-export from original locations
3. **Manual verification** - Inspect each extraction carefully
4. **Documentation** - Track every change
5. **Rollback plan** - Keep original files as .backup until verified

### What Could Go Wrong
- **Import errors** - Circular dependencies or missing imports
- **Runtime errors** - Broken references to moved functions
- **Lost functionality** - Accidentally omitting code during extraction
- **Middleware issues** - Routes losing access to request context
- **Database issues** - Connection pooling or transaction problems

---

## Execution Plan

### Pre-Refactoring Checklist
- [x] Analyzed server.py structure
- [x] Analyzed test_runner.py structure
- [x] Analyzed plan_orchestrator.py structure
- [x] Identified logical groupings
- [x] Created proposed directory structure
- [ ] **AWAITING APPROVAL** - User reviews and approves this plan
- [ ] Install dependencies and run tests (if possible)
- [ ] Create backup of original files

### Phase 1: Models (Estimated: 30 minutes)
1. Create `backend/models/__init__.py`
2. Create `backend/models/schemas.py`
3. Extract all Pydantic models from server.py
4. Add imports to server.py: `from models.schemas import *`
5. Verify no syntax errors
6. **Checkpoint:** Manual inspection

### Phase 2: Utilities (Estimated: 30 minutes)
1. Create `backend/utils/__init__.py`
2. Create `backend/utils/helpers.py`
3. Extract utility functions
4. Add imports to server.py
5. Verify no syntax errors
6. **Checkpoint:** Manual inspection

### Phase 3: Routes (Estimated: 3-4 hours)
For each route group:
1. Create route file (e.g., `routes/system.py`)
2. Extract routes and dependencies
3. Create APIRouter instance
4. Include in server.py: `app.include_router(system_router)`
5. Verify no syntax errors
6. **Checkpoint:** Manual inspection

### Phase 4: test_runner (Estimated: 2 hours)
1. Extract executor logic
2. Extract step handlers
3. Extract capture logic
4. Extract recovery logic
5. Update imports in test_runner.py
6. **Checkpoint:** Manual inspection

### Phase 5: plan_orchestrator (Estimated: 2 hours)
1. Extract inventory phase
2. Extract understanding phase
3. Extract areas phase
4. Extract generation phase
5. Extract finalize phase
6. Update imports in plan_orchestrator.py
7. **Checkpoint:** Manual inspection

---

## Rollback Plan

If anything breaks:
1. Stop immediately
2. Restore from .backup files
3. Document what went wrong
4. Revise approach

---

## Success Criteria

After refactoring:
- [ ] All original files are <1,000 lines
- [ ] No circular import errors
- [ ] All routes still accessible at same URLs
- [ ] All models still importable from original locations
- [ ] Code is more maintainable and easier to navigate
- [ ] No functionality lost

---

## Recommendation

**Given the high risk and inability to run tests, I recommend:**

### Option A: Conservative Approach (Recommended)
1. **Only refactor server.py** (largest and most critical)
2. Extract models and utilities (lowest risk)
3. Leave test_runner.py and plan_orchestrator.py as-is for now
4. **Benefit:** Reduces server.py from 6,213 to ~1,500 lines
5. **Risk:** Medium (still no test verification)

### Option B: Full Refactoring
1. Refactor all three files as planned
2. **Benefit:** Complete modularization
3. **Risk:** High (no test verification, 10,000+ lines changed)

### Option C: Defer Until Tests Work
1. Install dependencies and establish test baseline first
2. Then refactor with safety net
3. **Benefit:** Can verify nothing breaks
4. **Risk:** Low, but requires environment setup

---

## Next Steps

**Please review this plan and choose:**
1. **Approve Option A** - Refactor only server.py (models + utilities)
2. **Approve Option B** - Full refactoring of all three files
3. **Approve Option C** - Install dependencies first, then refactor
4. **Modify the plan** - Suggest changes to the approach
5. **Cancel** - Don't refactor at this time

**I will not proceed without your explicit approval.**

---

**Document Status:** Awaiting User Approval  
**Prepared by:** Engineering Team  
**Review Date:** May 25, 2026

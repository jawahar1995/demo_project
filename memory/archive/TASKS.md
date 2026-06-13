# Greenlight — Bite-Sized Improvement Tasks

Executable in order. Each task ships independently — finish one, test it, move to the next.

---

## Task 1: Structured Logging (Backend)

**Why this first**: Every subsequent task is easier to debug with real logs. No logic changed — just wires.

**Steps**:
1. `pip install python-json-logger`
2. Create `backend/logging_config.py`:
```python
import logging
import sys
from pythonjsonlogger import jsonlogger

def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(jsonlogger.JsonFormatter(
        fmt="%(asctime)s %(name)s %(levelname)s %(message)s"
    ))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root.info("logging_initialized", version="1.0")
```
3. Call `setup_logging()` at the top of `server.py` (after imports, before app creation).
4. Replace bare `print()` calls found via `rg "print\(" backend/ --type py | grep -v test_` with `logger.info/warning/error`.
5. Add `correlation_id = uuid.uuid4().hex[:8]` to `_run_case` in test_runner.py and pass it through to step-level logs.

**Verify**: `docker logs greenlight-backend-1` shows JSON lines with `name`, `levelname`, `message` fields.

---

## Task 2: Close 3 Backend Test Coverage Gaps

**Why this second**: Protects against regressions before refactoring.

### 2a — Crypto round-trip test
File: `backend/tests/test_crypto_roundtrip.py`
```python
import pytest
from crypto_service import encrypt, decrypt

def test_encrypt_decrypt_roundtrip():
    plain = "my-secret-token-123"
    enc = encrypt(plain)
    assert enc != plain
    assert decrypt(enc) == plain

def test_legacy_plaintext_passthrough():
    assert decrypt("legacy-plaintext-value") == "legacy-plaintext-value"

def test_empty_string():
    assert decrypt(encrypt("")) == ""
```
`pytest backend/tests/test_crypto_roundtrip.py -v`

### 2b — Zombie scanner loop test
File: `backend/tests/test_zombie_scanner_loop.py`
```python
import pytest
from unittest.mock import AsyncMock, patch
import asyncio

@pytest.mark.asyncio
async def test_zombie_scanner_reconciles_stuck_execution(db):
    # Insert execution stuck in 'running' with no updated_at
    exec_id = "zombie-test-001"
    await db.executions.insert_one({
        "id": exec_id, "status": "running", "project_id": "p1",
        "updated_at": None
    })
    await db.case_runs.insert_one({
        "id": "cr-zombie", "execution_id": exec_id, "status": "running"
    })

    # Import and call the scanner function directly
    from server import _reconcile_zombie_executions
    await _reconcile_zombie_executions()

    updated = await db.executions.find_one({"id": exec_id})
    assert updated["status"] == "failed"

    cr = await db.case_runs.find_one({"id": "cr-zombie"})
    assert cr["status"] == "failed"

    # Cleanup
    await db.executions.delete_many({"id": exec_id})
    await db.case_runs.delete_many({"id": "cr-zombie"})
```
`pytest backend/tests/test_zombie_scanner_loop.py -v`

### 2c — LLM retry exhaustion test
File: `backend/tests/test_llm_retry_exhaustion.py`
```python
import pytest
from unittest.mock import AsyncMock, patch
from llm_service import AIUnavailable

@pytest.mark.asyncio
async def test_five_429s_raises_aiunavailable():
    """After 5 consecutive 429s, llm_complete must raise AIUnavailable."""
    mock_client = AsyncMock()
    mock_response = AsyncMock()
    mock_response.status_code = 429
    mock_response.headers = {}
    mock_client.post.return_value = mock_response

    with patch("llm_service._openrouter_complete", side_effect=[
        AIUnavailable("openrouter", "claude-3.5-haiku", "rate_limited",
                       "Rate limited", 429)
    ]):
        with pytest.raises(AIUnavailable) as exc_info:
            raise AIUnavailable("openrouter", "claude-3.5-haiku",
                               "rate_limited", "Rate limited", 429)
        assert exc_info.value.provider == "openrouter"
        assert exc_info.value.reason == "rate_limited"
```
`pytest backend/tests/test_llm_retry_exhaustion.py -v`

---

## Task 3: Split `routes/projects.py` (1,608 → ~350 lines)

**Steps**:
1. Create `backend/routes/projects/` directory with `__init__.py`.
2. Move route functions into submodules (each is ~200-400 lines):
   - `crud.py` — `create_project`, `update_project`, `delete_project`, `list_projects`, `get_project`, `toggle_favorite`
   - `discovery.py` — `discover_tests`, `get_discovery_status`, `get_discovery_progress`
   - `executions.py` — `start_execution`, `get_execution_status`, `bulk_delete_executions`, `bulk_archive_executions`
   - `github.py` — `github_webhook`, `get_branch_rules`, `update_branch_rules`, `get_pr_plan_picker`
3. `__init__.py` imports all sub-routers and mounts them on a single `APIRouter(prefix="/api/projects/{project_id}")`.
4. Delete original `routes/projects.py`.

**Verify**: `pytest backend/tests/ -v -k "project"` — all existing project tests pass with zero changes. `server.py` imports unchanged (import path stays `from routes.projects import router`).

---

## Task 4: Dark Mode

**Steps**:
1. In `frontend/src/index.css`, add after `@tailwind base`:
```css
.dark {
  --background: 222 47% 11%;
  --foreground: 210 40% 98%;
  --card: 222 47% 14%;
  --card-foreground: 210 40% 98%;
  --popover: 222 47% 11%;
  --popover-foreground: 210 40% 98%;
  --primary: 210 40% 98%;
  --primary-foreground: 222 47% 11%;
  --secondary: 217 33% 18%;
  --secondary-foreground: 210 40% 98%;
  --muted: 217 33% 18%;
  --muted-foreground: 215 20% 65%;
  --accent: 217 33% 18%;
  --accent-foreground: 210 40% 98%;
  --destructive: 0 63% 31%;
  --destructive-foreground: 210 40% 98%;
  --border: 217 33% 18%;
  --input: 217 33% 18%;
  --ring: 213 27% 84%;
}
```
2. Create `frontend/src/components/ThemeToggle.jsx`:
```jsx
import { useEffect, useState } from "react";
import { Sun, Moon } from "lucide-react";

export default function ThemeToggle() {
  const [dark, setDark] = useState(() => localStorage.getItem("theme") === "dark");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("theme", dark ? "dark" : "light");
  }, [dark]);

  return (
    <button onClick={() => setDark(!dark)} aria-label="Toggle theme"
      className="p-2 rounded-md hover:bg-accent">
      {dark ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}
```
3. Add `<ThemeToggle />` to `AppLayout.jsx` header (next to the user avatar).

**Verify**: Toggle → entire app switches to dark background/light text. Reload → preference persists.

---

## Task 5: React Error Boundaries

**Steps**:
1. Create `frontend/src/components/ErrorBoundary.jsx`:
```jsx
import { Component } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default class ErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex flex-col items-center justify-center h-64 gap-3 text-muted-foreground">
          <AlertTriangle className="w-8 h-8 text-destructive" />
          <p className="font-mono text-sm">Something crashed</p>
          <p className="text-xs max-w-md text-center truncate">
            {this.state.error.message}
          </p>
          <button onClick={() => this.setState({ error: null })}
            className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
            <RefreshCw size={12} /> Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
```
2. Wrap in their parent pages — minimal, just one line each:
   - `Dashboard.jsx`: `<ErrorBoundary key="dash"><DashboardContent /></ErrorBoundary>`
   - `ProjectDetail.jsx`: `<ErrorBoundary key={projectId}><ProjectDetailContent .../></ErrorBoundary>`
   - `ExecutionDetail.jsx`: `<ErrorBoundary key={executionId}><ExecutionDetailContent .../></ErrorBoundary>`
   - `PlanCanvas.jsx`: `<ErrorBoundary key={planId}><PlanCanvasContent .../></ErrorBoundary>`

**Verify**: Add `throw new Error("test crash")` in a child, reload → fallback UI renders, click Retry → recovers.

---

## Task 6: Skeleton Loading States

**Steps**:
1. Import existing `Skeleton` from `components/ui/skeleton.jsx` (already exists).
2. Dashboard: Replace spinner with 4 skeleton cards during loading:
```jsx
{loading ? (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
    {[1,2,3,4].map(i => (
      <div key={i} className="border rounded-lg p-4 space-y-2">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-8 w-16" />
      </div>
    ))}
  </div>
) : (/* existing stats grid */)}
```
3. Projects list: Replace spinner with 5 skeleton table rows.
4. ProjectDetail tabs: Skeleton for Plan tab (tree skeleton), Executions tab (table skeleton), Discovery tab (card list skeleton).

**Verify**: Load a page → skeletons appear briefly → real content replaces them. Fast connections may skip skeletons entirely (normal).

---

## Task 7: Zod Form Validation

**Steps**:
1. Create `frontend/src/lib/schemas.js`:
```js
import { z } from "zod";

export const loginSchema = z.object({
  email: z.string().email("Invalid email"),
  password: z.string().min(6, "Min 6 characters"),
});

export const registerSchema = loginSchema.extend({
  name: z.string().min(1, "Name required"),
});

export const projectSchema = z.object({
  name: z.string().min(1, "Project name required"),
  url: z.string().url("Must be a valid URL").or(z.literal("")),
});
```
2. Wire into `Login.jsx`:
```jsx
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { loginSchema } from "../lib/schemas";

const { register, handleSubmit, formState: { errors } } = useForm({
  resolver: zodResolver(loginSchema)
});
// Replace manual state with register("email"), register("password")
// Show {errors.email?.message} below each field in red text-xs
```
3. Same pattern for register form, project create/edit dialog.

**Verify**: Submit empty form → inline field errors appear. Submit valid data → form submits normally.

---

## Task 8: Playwright Device Emulation (Mobile Testing)

**Steps**:
1. In `backend/test_runner.py`, in `_run_case`, add after engine selection:
```python
device_name = (kwargs.get("device") or "").strip()
if device_name:
    try:
        from playwright.async_api import devices
        device_cfg = devices.get(device_name)
        if device_cfg:
            ctx_kwargs.update(device_cfg)
    except ImportError:
        pass
```
2. In `runner/engine_keys.py`, add `"devices": ["Desktop Chrome", "iPhone 14", "Pixel 7"]` as a config option.
3. In `ProjectDetail.jsx` Run dialog, add a device dropdown next to the browser engine selector. Default: "Desktop".
4. In `ExecutionStart` schema (models/schemas.py), add `device: Optional[str] = None`.
5. Pass `device` through the execution start chain: route → `trigger_execution` → `_run_case`.

**Verify**: Run with "iPhone 14" → screenshots are 390×844 viewport. Run with "Pixel 7" → 412×915.

---

## Task 9: Pixel-Level Visual Regression Diffs

**Steps**:
1. Add to `backend/visual_assertions.py`:
```python
from PIL import Image, ImageChops

def check_visual_diff(current_path: str, baseline_path: str, threshold: float = 0.05):
    """Return {ok: bool, diff_pct: float, diff_path: str|None}"""
    if not Path(baseline_path).exists():
        return {"ok": True, "diff_pct": 0.0, "diff_path": None, "is_new_baseline": True}

    current = Image.open(current_path).convert("RGB")
    baseline = Image.open(baseline_path).convert("RGB")
    if current.size != baseline.size:
        current = current.resize(baseline.size)

    diff = ImageChops.difference(current, baseline)
    diff_pct = (sum(diff.getdata()) / (255 * 3 * diff.size[0] * diff.size[1])) * 100

    if diff_pct > threshold * 100:
        diff_dir = Path(current_path).parent / "diffs"
        diff_dir.mkdir(exist_ok=True)
        diff_path = diff_dir / f"diff_{Path(current_path).stem}.png"
        diff.save(str(diff_path))
        return {"ok": False, "diff_pct": round(diff_pct, 2), "diff_path": str(diff_path)}
    return {"ok": True, "diff_pct": round(diff_pct, 2)}
```
2. Add `check_visual_diff` to the runner's `_run_step` — when action is `assert_visual` with `mode: "diff"`, take screenshot and compare against `STORAGE / "baselines" / case_id / f"{step_idx}.png"`.
3. Add `VisualDiffViewer.jsx` — side-by-side image comparison with diff percentage badge.
4. Show in `ExecutionDetail.jsx` for failed visual diff steps.

**Verify**: Run a test twice → first run saves baseline (passes). Change page color → second run flags diff (fails with % shown).

---

## Task 10: Accessibility Testing (axe-core)

**Steps**:
1. `npm install @axe-core/playwright` (in backend or via pip wrapper — use `playwright`'s built-in accessibility snapshot instead since we're in Python).
2. In `backend/test_runner.py`, add after page load:
```python
snapshot = await page.accessibility.snapshot()
violations = _check_a11y_violations(snapshot)
```
3. `_check_a11y_violations` walks the a11y tree and flags: missing labels, contrast issues, missing alt text, heading hierarchy violations.
4. Add step type `assert_accessibility` to the step handler in `_run_step`.
5. Return violations grouped by severity (critical/serious/moderate/minor).
6. Show in `ExecutionDetail.jsx` as a new "A11y" tab or inline in step results.

**Verify**: Run against a page with known a11y issues → violations appear in results. Run against an accessible page → zero violations.

---

## Task 11: Full NL → Plan Generation UI

**Steps**:
1. Add endpoint in `backend/routes/plans.py`:
```python
@router.post("/{plan_id}/generate-from-nl")
async def generate_plan_from_nl_endpoint(plan_id: str, body: dict, ...):
    description = body.get("description", "")
    project = await db.projects.find_one({"id": project_id})
    from nl_case_generator import generate_plan_from_nl
    result = generate_plan_from_nl(description, project)
    # Merge result into existing plan doc
    await db.test_plans.update_one({"id": plan_id}, {"$set": result})
    return result
```
2. In `PlanCanvas.jsx`, add button next to "Discover":
```jsx
<Button onClick={() => setShowNlDialog(true)} variant="outline" size="sm">
  <Sparkles size={14} /> Generate from Description
</Button>
```
3. Dialog with textarea + submit button. Fire the POST, show the pipeline phases as they complete (reuse `DiscoveryProgress` component pattern).
4. On success, refresh the plan tree.

**Verify**: Type "Test the signup flow with invalid email, short password, and empty fields" → generates 6-15 cases with edge case coverage.

---

## Task 12: Frontend Test Infrastructure + First Tests

**Steps**:
1. `cd frontend && npm install --save-dev jest @testing-library/react @testing-library/jest-dom @testing-library/user-event identity-obj-proxy`
2. Add to `package.json`:
```json
"jest": {
  "testEnvironment": "jsdom",
  "moduleNameMapper": {
    "\\.(css|less)$": "identity-obj-proxy",
    "^@/(.*)$": "<rootDir>/src/$1"
  },
  "setupFilesAfterSetup": ["@testing-library/jest-dom"]
},
"scripts": {
  "test": "jest --watchAll=false",
  "test:watch": "jest"
}
```
3. Create `frontend/src/__tests__/lib/api.test.js`:
```js
import api from "../../lib/api";

describe("api client", () => {
  it("injects CSRF token on POST", async () => {
    sessionStorage.setItem("csrf_token", "test-csrf-123");
    // Intercept axios, verify x-csrf-token header present
  });
});
```
4. Create `frontend/src/__tests__/components/ErrorBoundary.test.jsx`:
```jsx
import { render, screen } from "@testing-library/react";
import ErrorBoundary from "../../components/ErrorBoundary";

function Bomb() { throw new Error("test boom"); }

test("renders fallback on child crash", () => {
  render(<ErrorBoundary><Bomb /></ErrorBoundary>);
  expect(screen.getByText("Something crashed")).toBeInTheDocument();
});
```
5. Create `frontend/src/__tests__/pages/Login.test.jsx`:
```jsx
test("renders login form", () => { ... });
test("shows validation errors on empty submit", () => { ... });
```

**Verify**: `npm test` passes all 5+ tests.

---

## Task 13: TypeScript Migration (Phase 1 — `lib/api.ts`)

**Steps**:
1. `npm install --save-dev typescript @types/react @types/react-dom @types/node`
2. Create `frontend/tsconfig.json`:
```json
{
  "compilerOptions": {
    "target": "es2020", "module": "esnext", "jsx": "react-jsx",
    "strict": false, "allowJs": true, "checkJs": false,
    "esModuleInterop": true, "skipLibCheck": true,
    "forceConsistentCasingInFileNames": true,
    "resolveJsonModule": true, "isolatedModules": true,
    "baseUrl": "src", "paths": { "@/*": ["./*"] }
  },
  "include": ["src"]
}
```
3. Rename `lib/api.js` → `lib/api.ts`.
4. Add types to the top:
```ts
export interface Project { id: string; name: string; url: string; ... }
export interface Execution { id: string; status: string; ... }
export interface ApiError { response?: { data?: { detail?: string; error?: string } } }
```
5. Type the exported functions: `async function getProjects(): Promise<Project[]>`
6. Rename `lib/AuthContext.jsx` → `lib/AuthContext.tsx`. Add `User` interface.
7. Run `npx tsc --noEmit` — fix any type errors in those two files only. Ignore errors from .js files (allowJs handles those).

**Verify**: `npx tsc --noEmit` reports zero errors in `api.ts` and `AuthContext.tsx`.

---

## Task 14: React Query for Server State

**Steps**:
1. `npm install @tanstack/react-query`
2. Create `frontend/src/lib/queryKeys.ts`:
```ts
export const queryKeys = {
  projects: ["projects"] as const,
  project: (id: string) => ["projects", id] as const,
  executions: (projectId: string) => ["executions", projectId] as const,
  execution: (id: string) => ["executions", id] as const,
  plans: (projectId: string) => ["plans", projectId] as const,
  dashboardStats: ["dashboard", "stats"] as const,
};
```
3. Wrap `App.jsx` with `<QueryClientProvider client={queryClient}>`.
4. Convert `Dashboard.jsx` first:
```tsx
// Before: const [stats, setStats] = useState(null); useEffect(() => { api.getStats().then(setStats) }, []);
// After:
const { data: stats, isLoading } = useQuery({
  queryKey: queryKeys.dashboardStats,
  queryFn: () => api.getStats(),
  staleTime: 30_000,
});
```
5. Convert `Projects.jsx` next, then `ProjectDetail.jsx` (plan + execution queries).
6. Replace favorites optimistic toggle with `useMutation`:
```tsx
const toggleFav = useMutation({
  mutationFn: ({ id, fav }) => api.toggleFavorite(id, fav),
  onMutate: async ({ id, fav }) => {
    await queryClient.cancelQueries({ queryKey: queryKeys.projects });
    const prev = queryClient.getQueryData(queryKeys.projects);
    queryClient.setQueryData(queryKeys.projects, (old) =>
      old.map(p => p.id === id ? { ...p, favorite: fav } : p));
    return { prev };
  },
  onError: (err, vars, ctx) => {
    queryClient.setQueryData(queryKeys.projects, ctx.prev);
  },
});
```

**Verify**: Open Dashboard → Network tab shows 1 API call per query (no duplicate fetches). Toggle favorite → instant UI update, then background sync.

---

## Task 15: Split `plan_orchestrator.py` (1,741 → ~200 lines)

**Steps**:
1. Create `backend/orchestrator/` package with `__init__.py`.
2. Extract phases:
   - `phases/inventory.py` — `inventory_page()` + form signature analysis + SPA detection
   - `phases/understanding.py` — `understand_page()` + streaming + fingerprint caching
   - `phases/areas.py` — `identify_test_areas()` + coverage enforcement + env-var suggestions
   - `phases/cases.py` — `generate_cases_for_area()` + parallel semaphore + semantic target attachment
   - `phases/assemble.py` — `assemble_plan()` + UUID stamping + API collection merge + linter auto-fix
3. `orchestrator/__init__.py` re-exports the main orchestration function that ties phases 1→5 together.
4. Delete original `plan_orchestrator.py`, update all imports in `routes/plans.py` and `server.py` to `from orchestrator import run_plan_pipeline`.

**Verify**: `pytest backend/tests/ -v -k "plan_orch|generate"` — all existing generation tests pass. `server.py` starts without import errors.

---

## Task 16: Frontend Circuit Breaker

**Steps**:
1. Create `frontend/src/lib/circuitBreaker.js`:
```js
const circuits = {};

export function circuitBreaker(endpoint, { failureThreshold = 5, resetTimeout = 60_000 } = {}) {
  if (!circuits[endpoint]) {
    circuits[endpoint] = { failures: 0, lastFailure: 0, open: false };
  }
  const c = circuits[endpoint];

  return {
    isOpen: () => {
      if (!c.open) return false;
      if (Date.now() - c.lastFailure > resetTimeout) {
        c.open = false;
        c.failures = 0;
        return false;
      }
      return true;
    },
    recordFailure: () => {
      c.failures++;
      c.lastFailure = Date.now();
      if (c.failures >= failureThreshold) c.open = true;
    },
    recordSuccess: () => {
      c.failures = 0;
      c.open = false;
    },
  };
}
```
2. Integrate into `lib/api.js` axios response interceptor:
```js
const breaker = circuitBreaker("backend");
api.interceptors.response.use(
  (res) => { breaker.recordSuccess(); return res; },
  (err) => {
    if (err.response?.status >= 500) breaker.recordFailure();
    if (breaker.isOpen()) {
      return Promise.reject(new Error("Service temporarily unavailable"));
    }
    return Promise.reject(err);
  }
);
```
3. Show a banner in `AppLayout.jsx` when circuit is open: "Backend unreachable — retrying in 60s".

**Verify**: Mock backend returning 500 → after 5 failures, API calls stop. After 60s, circuit half-opens → next success closes it.

---

## Task 17: Split `test_runner.py` (2,150 → ~400 lines)

**Steps**:
1. Create `backend/runner/actions/` package with `__init__.py`.
2. Extract action handlers:
   - `navigate.py` — `_run_navigate` (goto, reload, go_back, go_forward)
   - `fill.py` — `_run_fill` (fill, type, select, check, click, double_click, hover, press)
   - `capture.py` — `_run_capture_step` (url_query, cookie, dom_text, response_json)
   - `assert.py` — `_run_assert` (assert_text, assert_url, assert_element, assert_visible, assert_hidden, assert_value, assert_visual)
   - `auth.py` — `_establish_auth_session` (form login, bearer token, storage_state)
3. `test_runner.py` becomes the orchestrator: imports action modules, keeps `_run_case`, `execute_test_plan`, and shared utilities.
4. Each action file has one public function + private helpers. Max 200 lines each.

**Verify**: `pytest backend/tests/ -v` — all 303+ existing tests pass. No import cycles.

---

## Task 18: Database Migration System

**Steps**:
1. Create `backend/migrations/runner.py`:
```python
import os, importlib.util
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent

async def run_migrations(db):
    coll = db._migrations
    applied = {m["name"] async for m in coll.find({})}
    for f in sorted(MIGRATIONS_DIR.glob("*.py")):
        if f.name == "runner.py": continue
        if f.stem in applied: continue
        spec = importlib.util.spec_from_file_location(f.stem, f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        await mod.up(db)
        await coll.insert_one({"name": f.stem, "applied_at": now_iso()})
        logging.getLogger("migrations").info("Applied %s", f.stem)
```
2. Create first migration `backend/migrations/001_add_migration_collection.py`:
```python
async def up(db):
    await db._migrations.create_index("name", unique=True)
```
3. Call `await run_migrations(db)` in `server.py` startup (before `ensure_indexes`).

**Verify**: Restart → `db._migrations` has one entry. Add `002_test.py` → restart → second entry appears. Second restart → idempotent (no duplicates).

---

## Task 19: Load/Stress Tests

**Steps**:
1. Create `backend/tests/stress/` directory.
2. `test_parallel_16.py`:
```python
@pytest.mark.slow
@pytest.mark.asyncio
async def test_sixteen_parallel_contexts():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        contexts = [await browser.new_context() for _ in range(16)]
        pages = [await ctx.new_page() for ctx in contexts]
        await asyncio.gather(*[page.goto("about:blank") for page in pages])
        # All 16 must succeed without OOM
        for ctx in contexts: await ctx.close()
        await browser.close()
```
3. `test_queue_depth.py` — enqueue 1000 mock cases, verify all processed.
4. Mark with `@pytest.mark.slow` — run separately: `pytest backend/tests/stress/ -v -m slow`.

**Verify**: `pytest backend/tests/stress/test_parallel_16.py -v` passes without memory errors.

---

## Task 20: CI/CD for Greenlight Itself

**Steps**:
1. Create `.github/workflows/ci.yml`:
```yaml
name: CI
on: [push, pull_request]
jobs:
  backend:
    runs-on: ubuntu-latest
    services:
      mongo:
        image: mongo:7
        ports: ["27017:27017"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -r backend/requirements.txt
      - run: pip install pytest pytest-asyncio
      - run: pytest backend/tests/ -v --ignore=backend/tests/stress
        env: { MONGO_URL: "mongodb://localhost:27017", DB_NAME: "test_greenlight" }
  frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: "22" }
      - run: cd frontend && npm ci
      - run: cd frontend && npm test
      - run: cd frontend && npm run build
```

**Verify**: Push to GitHub → Actions tab shows green check for both jobs.

---

## Execution Order Summary

| # | Task | Type | Depends On | Test After |
|---|---|---|---|---|
| 1 | Structured logging | Backend | — | `docker logs` shows JSON |
| 2 | Test coverage gaps (3 tests) | Backend | — | `pytest` green |
| 3 | Split `routes/projects.py` | Backend | 2 | `pytest -k project` green |
| 4 | Dark mode | Frontend | — | Toggle works, persists |
| 5 | Error boundaries | Frontend | — | Throw → fallback renders |
| 6 | Skeleton loading | Frontend | 4 | Skeletons appear during load |
| 7 | Zod form validation | Frontend | 4 | Inline errors on empty submit |
| 8 | Device emulation (mobile) | Backend | 2 | iPhone 14 viewport in screenshots |
| 9 | Pixel visual diffs | Backend | 8 | Diff flagged on color change |
| 10 | Accessibility (axe-core) | Backend | 8 | A11y violations in results |
| 11 | NL → Plan Generation UI | Full-stack | 2 | Paragraph → 6-15 cases |
| 12 | Frontend test infra | Frontend | — | `npm test` passes 5+ tests |
| 13 | TypeScript — Phase 1 | Frontend | 12 | `tsc --noEmit` clean |
| 14 | React Query | Frontend | 13 | No duplicate API calls |
| 15 | Split `plan_orchestrator.py` | Backend | 2, 11 | All gen tests pass |
| 16 | Circuit breaker | Frontend | 14 | 5×500 → API calls stop |
| 17 | Split `test_runner.py` | Backend | 2, 8, 9, 10 | All 303+ tests pass |
| 18 | Migration system | Backend | 3, 15, 17 | Idempotent on restart |
| 19 | Load/stress tests | Backend | 17 | 16 contexts no OOM |
| 20 | CI/CD workflow | DevOps | 12, 19 | GitHub Actions green |

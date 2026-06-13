# Greenlight Technical Improvements

**Date:** May 25, 2026  
**Status:** Assessment Complete — Awaiting Prioritization

---

## Executive Summary

The Greenlight codebase is **feature-rich and production-grade** (v1.48, 303+ backend tests, 34 iterations shipped), but carries technical debt from rapid iteration. This document catalogs **42 specific improvements** across 7 categories, ranging from quick wins (hours) to major refactors (weeks).

**Key Findings:**
- Backend has **3 massive monolithic files** (6,213 + 2,209 + 1,906 lines)
- Frontend has **zero TypeScript** and **zero tests**
- **No CI/CD, Docker, or deployment automation** exists
- Code quality tooling is minimal

---

## 1. Architecture & Code Organization

### 1.1 Split server.py (6,213 lines)
**Category:** Architecture  
**Impact:** High  
**Effort:** High (2-3 weeks)  
**Description:** `server.py` is a 6,213-line monolith containing all FastAPI routes, middleware, database operations, and business logic. Split into domain-specific routers:
- `routes/auth.py` — authentication endpoints
- `routes/projects.py` — project CRUD
- `routes/executions.py` — test execution management
- `routes/plans.py` — test plan operations
- `routes/analytics.py` — analytics endpoints
- `routes/integrations.py` — Jira/Linear/GitHub webhooks

**Benefits:**
- Faster IDE navigation and code search
- Easier onboarding for new developers
- Reduced merge conflicts
- Clearer separation of concerns

**Current State:**
```python
# server.py contains:
- 100+ route handlers
- Database connection setup
- CORS middleware
- Authentication dependencies
- Background task scheduling
- File upload handling
- WebSocket connections
```

---

### 1.2 Split test_runner.py (2,209 lines)
**Category:** Architecture  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** `test_runner.py` handles Playwright execution, step interpretation, screenshot capture, and result aggregation. Extract into:
- `runner/executor.py` — core Playwright execution loop
- `runner/steps.py` — step type handlers (click, fill, assert, etc.)
- `runner/screenshots.py` — screenshot capture and storage
- `runner/results.py` — result aggregation and reporting

**Benefits:**
- Easier to add new step types
- Clearer execution flow
- Better testability

---

### 1.3 Split plan_orchestrator.py (1,906 lines)
**Category:** Architecture  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** The 5-phase plan generation orchestrator is a single file. Extract phases into:
- `orchestrator/inventory.py` — Phase 1: HTML parsing
- `orchestrator/understanding.py` — Phase 2: Page summarization
- `orchestrator/areas.py` — Phase 3: Test area identification
- `orchestrator/generation.py` — Phase 4: Parallel case generation
- `orchestrator/finalize.py` — Phase 5: Assembly and linting

**Benefits:**
- Each phase independently testable
- Easier to A/B test different AI prompts
- Clearer observability per phase

---

### 1.4 Add Database Migration System
**Category:** Architecture  
**Impact:** High  
**Effort:** Medium (3-5 days)  
**Description:** MongoDB schema is implicit (defined in code). Add a migration system:
- Track schema versions in a `migrations` collection
- Write migration scripts for breaking changes
- Auto-run migrations on startup
- Rollback support

**Benefits:**
- Safe schema evolution
- No manual database fixes after deployments
- Clear audit trail of schema changes

**Implementation:**
```python
# migrations/001_add_project_tech_stack.py
async def up(db):
    await db.projects.update_many(
        {"tech_stack": {"$exists": False}},
        {"$set": {"tech_stack": ""}}
    )

async def down(db):
    await db.projects.update_many({}, {"$unset": {"tech_stack": ""}})
```

---

### 1.5 Add API Versioning
**Category:** Architecture  
**Impact:** Medium  
**Effort:** Medium (3-5 days)  
**Description:** All routes are currently `/api/...` with no versioning. Add `/api/v1/...` prefix and versioning strategy:
- URL-based versioning (`/api/v1/`, `/api/v2/`)
- Header-based versioning (`Accept: application/vnd.greenlight.v1+json`)
- Deprecation policy (6-month notice before removing versions)

**Benefits:**
- Safe breaking changes
- Gradual client migration
- Clear API contract

---

## 2. Code Quality & Maintainability

### 2.1 Add TypeScript to Frontend
**Category:** Code Quality  
**Impact:** High  
**Effort:** High (2-3 weeks)  
**Description:** Frontend is 100% JavaScript (JSX). Migrate to TypeScript:
- Add `tsconfig.json` with strict mode
- Convert components incrementally (`.jsx` → `.tsx`)
- Add type definitions for API responses
- Use TypeScript for all new code

**Benefits:**
- Catch type errors at compile time
- Better IDE autocomplete
- Self-documenting code
- Easier refactoring

**Migration Strategy:**
1. Add TypeScript config and allow JS/TS mix
2. Convert leaf components first (buttons, inputs)
3. Convert pages one at a time
4. Add API response types
5. Enable strict mode

---

### 2.2 Add Frontend Tests
**Category:** Code Quality  
**Impact:** High  
**Effort:** High (2-4 weeks)  
**Description:** Frontend has **zero tests**. Add:
- Unit tests for utility functions (Jest)
- Component tests (React Testing Library)
- Integration tests for critical flows (login, project creation, test execution)
- E2E tests for happy paths (Playwright)

**Target Coverage:** 70% for critical paths

**Test Categories:**
```
frontend/
  __tests__/
    components/
      StatusBadge.test.jsx
      TestPlanView.test.jsx
      ExecutionTimeline.test.jsx
    pages/
      Login.test.jsx
      ProjectDetail.test.jsx
    lib/
      api.test.js
      utils.test.js
```

---

### 2.3 Add ESLint and Prettier
**Category:** Code Quality  
**Impact:** Medium  
**Effort:** Low (1 day)  
**Description:** No code quality tooling configured. Add:
- ESLint with React, hooks, and accessibility rules
- Prettier for consistent formatting
- Pre-commit hooks (Husky + lint-staged)
- CI checks for lint errors

**Configuration:**
```json
{
  "extends": [
    "eslint:recommended",
    "plugin:react/recommended",
    "plugin:react-hooks/recommended",
    "plugin:jsx-a11y/recommended",
    "prettier"
  ]
}
```

---

### 2.4 Add Python Type Hints
**Category:** Code Quality  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** Backend uses minimal type hints. Add comprehensive typing:
- All function signatures
- Pydantic models for request/response validation
- MyPy for static type checking
- Type hints in CI pipeline

**Benefits:**
- Catch type errors early
- Better IDE support
- Self-documenting code
- Easier to spot bugs

**Example:**
```python
# Before
def generate_test_plan(url, description, tech_stack):
    ...

# After
async def generate_test_plan(
    url: str,
    description: str,
    tech_stack: str,
    db: AsyncIOMotorDatabase
) -> TestPlan:
    ...
```

---

### 2.5 Remove Console.log Statements
**Category:** Code Quality  
**Impact:** Low  
**Effort:** Low (1 day)  
**Description:** Frontend has many `console.log` statements for debugging. Replace with:
- Proper logging library (winston, loglevel)
- Environment-based log levels
- Structured logging for debugging

**Benefits:**
- Cleaner production console
- Better debugging in development
- Easier to trace issues

---

### 2.6 Add Error Boundaries
**Category:** Code Quality  
**Impact:** Medium  
**Effort:** Low (2-3 days)  
**Description:** Frontend has no error boundaries. Add:
- Global error boundary at app root
- Feature-specific error boundaries (test plan view, execution timeline)
- User-friendly error messages
- Error reporting to backend (Sentry)

**Benefits:**
- Prevent app crashes
- Better user experience
- Easier to debug production issues

---

### 2.7 Improve Error Handling in Backend
**Category:** Code Quality  
**Impact:** Medium  
**Effort:** Medium (3-5 days)  
**Description:** Backend uses broad `except:` clauses. Improve:
- Catch specific exceptions
- Add error context
- Log stack traces
- Return structured error responses

**Example:**
```python
# Before
try:
    await db.projects.insert_one(project)
except:
    raise HTTPException(500, "Failed to create project")

# After
try:
    await db.projects.insert_one(project)
except DuplicateKeyError as e:
    logger.warning(f"Project with name '{project['name']}' already exists")
    raise HTTPException(409, "Project name already exists")
except PyMongoError as e:
    logger.error(f"Database error creating project: {e}", exc_info=True)
    raise HTTPException(500, "Database error", detail=str(e))
```

---

## 3. Testing & Quality Assurance

### 3.1 Add Integration Tests
**Category:** Testing  
**Impact:** High  
**Effort:** Medium (1-2 weeks)  
**Description:** Backend has 303+ unit tests but limited integration tests. Add:
- API endpoint integration tests (test full request/response cycle)
- Database integration tests (test real MongoDB operations)
- External service integration tests (mock OpenRouter, Jira, etc.)

**Benefits:**
- Catch integration bugs
- Test real database behavior
- Validate API contracts

---

### 3.2 Add Performance Tests
**Category:** Testing  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** No performance testing exists. Add:
- Load testing for API endpoints (Locust, k6)
- Benchmark critical paths (plan generation, test execution)
- Establish performance baselines
- Add performance regression tests

**Target Metrics:**
- API response time < 500ms (95th percentile)
- Plan generation < 30s for typical app
- Test execution scales linearly with parallelism

---

### 3.3 Add Visual Regression Tests
**Category:** Testing  
**Impact:** Medium  
**Effort:** Low (3-5 days)  
**Description:** Frontend has no visual regression tests. Add:
- Percy, Chromatic, or Playwright screenshots
- Baseline images for critical pages
- Visual diff on PRs

**Benefits:**
- Catch unintended UI changes
- Protect design consistency
- Automated UI testing

---

### 3.4 Improve Test Coverage Reporting
**Category:** Testing  
**Impact:** Low  
**Effort:** Low (1 day)  
**Description:** Add coverage reporting:
- Backend: pytest-cov with HTML report
- Frontend: Jest coverage with Istanbul
- CI integration with coverage thresholds
- Coverage badge in README

**Target:** 80% backend, 70% frontend

---

## 4. DevOps & Deployment

### 4.1 Add Docker Support
**Category:** DevOps  
**Impact:** High  
**Effort:** Medium (3-5 days)  
**Description:** No Docker configuration exists. Add:
- `Dockerfile` for backend (Python + Playwright)
- `Dockerfile` for frontend (Node.js + build)
- `docker-compose.yml` for local development
- Multi-stage builds for production images

**Benefits:**
- Consistent development environment
- Easy local setup (`docker-compose up`)
- Production-ready deployment
- Easier CI/CD

**Docker Compose Structure:**
```yaml
services:
  backend:
    build: ./backend
    ports: ["8000:8000"]
    environment:
      - MONGO_URL=mongodb://mongo:27017
    depends_on: [mongo]
  
  frontend:
    build: ./frontend
    ports: ["3000:3000"]
    environment:
      - REACT_APP_API_URL=http://localhost:8000
  
  mongo:
    image: mongo:7
    ports: ["27017:27017"]
    volumes: [mongo_data:/data/db]
```

---

### 4.2 Add CI/CD Pipeline
**Category:** DevOps  
**Impact:** High  
**Effort:** Medium (1 week)  
**Description:** No CI/CD configuration exists. Add GitHub Actions:
- **CI Pipeline:**
  - Run backend tests on PR
  - Run frontend tests on PR
  - Lint and type check
  - Build Docker images
  - Security scanning (Snyk, Trivy)

- **CD Pipeline:**
  - Deploy to staging on merge to main
  - Deploy to production on release tag
  - Smoke tests after deployment
  - Rollback on failure

**Benefits:**
- Automated testing on every PR
- Consistent deployments
- Faster feedback loop
- Reduced human error

---

### 4.3 Add Environment Configuration
**Category:** DevOps  
**Impact:** Medium  
**Effort:** Low (2-3 days)  
**Description:** Environment variables are loaded from `.env` but not documented. Add:
- `.env.example` with all required variables
- Environment validation on startup
- Different configs for dev/staging/prod
- Secret management strategy (Vault, AWS Secrets Manager)

**Benefits:**
- Clear environment requirements
- Prevent misconfiguration
- Easier onboarding

---

### 4.4 Add Monitoring and Alerting
**Category:** DevOps  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** No application monitoring exists. Add:
- **APM:** New Relic, Datadog, or OpenTelemetry
- **Error Tracking:** Sentry or Rollbar
- **Uptime Monitoring:** Pingdom or UptimeRobot
- **Alerting:** Slack/PagerDuty on critical errors

**Metrics to Track:**
- API response times
- Error rates
- Test execution success rates
- LLM API costs and latency
- Database query performance

---

### 4.5 Add Automated Backups
**Category:** DevOps  
**Impact:** Medium  
**Effort:** Low (2-3 days)  
**Description:** No backup strategy exists. Add:
- Daily MongoDB backups (mongodump)
- Backup retention policy (7 daily, 4 weekly, 12 monthly)
- Backup restoration testing
- Backup monitoring and alerting

**Implementation:**
```bash
#!/bin/bash
# backup.sh
BACKUP_DIR="/backups/mongo"
DATE=$(date +%Y%m%d_%H%M%S)

mongodump --uri="$MONGO_URL" --out="$BACKUP_DIR/$DATE"
tar -czf "$BACKUP_DIR/$DATE.tar.gz" -C "$BACKUP_DIR" "$DATE"
rm -rf "$BACKUP_DIR/$DATE"

# Upload to S3
aws s3 cp "$BACKUP_DIR/$DATE.tar.gz" s3://greenlight-backups/

# Cleanup old backups
find "$BACKUP_DIR" -name "*.tar.gz" -mtime +30 -delete
```

---

## 5. Security & Compliance

### 5.1 Add Security Headers
**Category:** Security  
**Impact:** Medium  
**Effort:** Low (1 day)  
**Description:** Add security headers to all responses:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `X-XSS-Protection: 1; mode=block`
- `Strict-Transport-Security`
- `Content-Security-Policy`

**Implementation:**
```python
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response
```

---

### 5.2 Add Rate Limiting
**Category:** Security  
**Impact:** Medium  
**Effort:** Low (2-3 days)  
**Description:** No rate limiting exists. Add:
- Per-IP rate limiting (100 requests/minute)
- Per-user rate limiting (1000 requests/hour)
- API endpoint-specific limits (plan generation: 10/hour)
- Rate limit headers in responses

**Benefits:**
- Prevent abuse
- Protect against DDoS
- Control LLM API costs

---

### 5.3 Add Audit Logging
**Category:** Security  
**Impact:** Medium  
**Effort:** Medium (3-5 days)  
**Description:** Partial audit logging exists. Expand to cover:
- All authentication events (login, logout, failed attempts)
- All data modifications (create, update, delete)
- All API token usage
- All admin actions
- Log retention and rotation

**Benefits:**
- Compliance (SOC2, GDPR)
- Security incident investigation
- User activity tracking

---

### 5.4 Add Dependency Scanning
**Category:** Security  
**Impact:** Medium  
**Effort:** Low (1 day)  
**Description:** Add automated dependency vulnerability scanning:
- GitHub Dependabot for automatic updates
- Snyk or Safety for Python dependencies
- npm audit for frontend dependencies
- CI integration to block vulnerable dependencies

**Benefits:**
- Catch vulnerabilities early
- Automated security updates
- Compliance requirements

---

### 5.5 Add Input Validation
**Category:** Security  
**Impact:** High  
**Effort:** Medium (1 week)  
**Description:** Input validation is inconsistent. Add:
- Pydantic models for all API inputs
- Strict validation rules
- Sanitization for user-provided data
- SQL injection prevention (already using MongoDB, but validate queries)
- XSS prevention in stored data

**Benefits:**
- Prevent injection attacks
- Data integrity
- Better error messages

---

## 6. Performance & Scalability

### 6.1 Add Database Indexes
**Category:** Performance  
**Impact:** High  
**Effort:** Low (2-3 days)  
**Description:** MongoDB indexes are not explicitly defined. Add:
- Compound indexes for common queries
- TTL indexes for temporary data
- Text indexes for search
- Index monitoring and optimization

**Example:**
```python
# Add indexes on startup
await db.projects.create_index([("org_id", 1), ("name", 1)], unique=True)
await db.executions.create_index([("project_id", 1), ("created_at", -1)])
await db.test_plans.create_index([("project_id", 1), ("archived", 1)])
```

**Benefits:**
- Faster queries (10-100x improvement)
- Reduced database load
- Better scalability

---

### 6.2 Add Caching Layer
**Category:** Performance  
**Impact:** Medium  
**Effort:** Medium (3-5 days)  
**Description:** No caching exists. Add:
- Redis for session storage
- Cache LLM API responses (5-15 min TTL)
- Cache project and plan data
- Cache invalidation strategy

**Benefits:**
- Faster response times
- Reduced LLM API costs
- Lower database load

---

### 6.3 Optimize LLM API Calls
**Category:** Performance  
**Impact:** Medium  
**Effort:** Medium (1 week)  
**Description:** LLM API calls are expensive and slow. Optimize:
- Prompt caching (reuse similar prompts)
- Response streaming (already implemented)
- Batch API calls where possible
- Model selection based on task complexity
- Token usage optimization

**Benefits:**
- 30-50% cost reduction
- Faster plan generation
- Better user experience

---

### 6.4 Add Connection Pooling
**Category:** Performance  
**Impact:** Medium  
**Effort:** Low (1-2 days)  
**Description:** MongoDB and HTTP clients may not use connection pooling. Add:
- Motor connection pool configuration
- httpx connection pooling
- Playwright browser pool

**Benefits:**
- Faster database operations
- Reduced connection overhead
- Better scalability

---

### 6.5 Add Pagination
**Category:** Performance  
**Impact:** Medium  
**Effort:** Medium (3-5 days)  
**Description:** API endpoints return all data without pagination. Add:
- Cursor-based pagination for large datasets
- Limit/offset for simple cases
- Pagination metadata in responses
- Default page sizes (50 items)

**Benefits:**
- Faster API responses
- Reduced memory usage
- Better scalability

---

## 7. Developer Experience

### 7.1 Add Comprehensive Documentation
**Category:** Developer Experience  
**Impact:** High  
**Effort:** Medium (1-2 weeks)  
**Description:** Documentation is internal (PRD). Add:
- **User Documentation:**
  - Getting started guide
  - Feature documentation
  - API reference
  - Troubleshooting guide

- **Developer Documentation:**
  - Architecture overview
  - Contributing guide
  - Code style guide
  - Deployment guide

**Tools:**
- Docusaurus or GitBook for user docs
- Sphinx for Python API docs
- Typedoc for TypeScript docs

---

### 7.2 Add Development Setup Script
**Category:** Developer Experience  
**Impact:** Medium  
**Effort:** Low (1-2 days)  
**Description:** No automated setup exists. Add:
- `setup.sh` / `setup.ps1` script
- Install dependencies
- Set up MongoDB
- Seed test data
- Start development servers

**Benefits:**
- Faster onboarding (5 minutes vs. 1 hour)
- Consistent development environment
- Reduced setup errors

---

### 7.3 Add Makefile / Task Runner
**Category:** Developer Experience  
**Impact:** Low  
**Effort:** Low (1 day)  
**Description:** No task automation exists. Add Makefile:
```makefile
.PHONY: dev test lint build

dev:
	cd backend && uvicorn server:app --reload
	cd frontend && npm start

test:
	cd backend && pytest
	cd frontend && npm test

lint:
	cd backend && mypy .
	cd frontend && npm run lint

build:
	cd frontend && npm run build
```

**Benefits:**
- Consistent commands
- Easier to remember
- Better documentation

---

### 7.4 Add Git Hooks
**Category:** Developer Experience  
**Impact:** Low  
**Effort:** Low (1 day)  
**Description:** Add pre-commit hooks:
- Run linter before commit
- Run tests before push
- Format code with Prettier/Black
- Check for secrets (no API keys in code)

**Tools:**
- Husky for Git hooks
- lint-staged for staged files
- pre-commit framework (Python)

---

### 7.5 Add IDE Configuration
**Category:** Developer Experience  
**Impact:** Low  
**Effort:** Low (1 day)  
**Description:** Add IDE configuration:
- VS Code settings (`.vscode/settings.json`)
- Recommended extensions
- Debugger configurations
- Code snippets

**Benefits:**
- Consistent development experience
- Faster onboarding
- Better debugging

---

## Summary Table

| # | Improvement | Category | Impact | Effort | Priority |
|---|-------------|----------|--------|--------|----------|
| 1.1 | Split server.py | Architecture | High | High | P1 |
| 1.2 | Split test_runner.py | Architecture | Medium | Medium | P2 |
| 1.3 | Split plan_orchestrator.py | Architecture | Medium | Medium | P2 |
| 1.4 | Add database migrations | Architecture | High | Medium | P1 |
| 1.5 | Add API versioning | Architecture | Medium | Medium | P3 |
| 2.1 | Add TypeScript | Code Quality | High | High | P1 |
| 2.2 | Add frontend tests | Code Quality | High | High | P1 |
| 2.3 | Add ESLint/Prettier | Code Quality | Medium | Low | P0 |
| 2.4 | Add Python type hints | Code Quality | Medium | Medium | P2 |
| 2.5 | Remove console.log | Code Quality | Low | Low | P3 |
| 2.6 | Add error boundaries | Code Quality | Medium | Low | P2 |
| 2.7 | Improve error handling | Code Quality | Medium | Medium | P2 |
| 3.1 | Add integration tests | Testing | High | Medium | P1 |
| 3.2 | Add performance tests | Testing | Medium | Medium | P2 |
| 3.3 | Add visual regression tests | Testing | Medium | Low | P2 |
| 3.4 | Improve coverage reporting | Testing | Low | Low | P3 |
| 4.1 | Add Docker support | DevOps | High | Medium | P0 |
| 4.2 | Add CI/CD pipeline | DevOps | High | Medium | P0 |
| 4.3 | Add environment config | DevOps | Medium | Low | P1 |
| 4.4 | Add monitoring/alerting | DevOps | Medium | Medium | P1 |
| 4.5 | Add automated backups | DevOps | Medium | Low | P1 |
| 5.1 | Add security headers | Security | Medium | Low | P1 |
| 5.2 | Add rate limiting | Security | Medium | Low | P1 |
| 5.3 | Add audit logging | Security | Medium | Medium | P2 |
| 5.4 | Add dependency scanning | Security | Medium | Low | P1 |
| 5.5 | Add input validation | Security | High | Medium | P1 |
| 6.1 | Add database indexes | Performance | High | Low | P0 |
| 6.2 | Add caching layer | Performance | Medium | Medium | P2 |
| 6.3 | Optimize LLM API calls | Performance | Medium | Medium | P2 |
| 6.4 | Add connection pooling | Performance | Medium | Low | P2 |
| 6.5 | Add pagination | Performance | Medium | Medium | P2 |
| 7.1 | Add documentation | DevEx | High | Medium | P1 |
| 7.2 | Add setup script | DevEx | Medium | Low | P2 |
| 7.3 | Add Makefile | DevEx | Low | Low | P3 |
| 7.4 | Add Git hooks | DevEx | Low | Low | P3 |
| 7.5 | Add IDE config | DevEx | Low | Low | P3 |

---

## Recommended Priority Order

### P0 — Do Now (Quick Wins with High Impact)
1. **2.3** Add ESLint/Prettier (Low effort, Medium impact)
2. **4.1** Add Docker support (Medium effort, High impact)
3. **4.2** Add CI/CD pipeline (Medium effort, High impact)
4. **6.1** Add database indexes (Low effort, High impact)

### P1 — Do Next (High Impact, Moderate Effort)
5. **1.1** Split server.py (High effort, High impact)
6. **1.4** Add database migrations (Medium effort, High impact)
7. **2.1** Add TypeScript (High effort, High impact)
8. **2.2** Add frontend tests (High effort, High impact)
9. **3.1** Add integration tests (Medium effort, High impact)
10. **4.3** Add environment config (Low effort, Medium impact)
11. **4.4** Add monitoring/alerting (Medium effort, Medium impact)
12. **4.5** Add automated backups (Low effort, Medium impact)
13. **5.1** Add security headers (Low effort, Medium impact)
14. **5.2** Add rate limiting (Low effort, Medium impact)
15. **5.4** Add dependency scanning (Low effort, Medium impact)
16. **5.5** Add input validation (Medium effort, High impact)
17. **7.1** Add documentation (Medium effort, High impact)

### P2 — Do Later (Medium Impact, Moderate Effort)
18. **1.2** Split test_runner.py
19. **1.3** Split plan_orchestrator.py
20. **2.4** Add Python type hints
21. **2.6** Add error boundaries
22. **2.7** Improve error handling
23. **3.2** Add performance tests
24. **3.3** Add visual regression tests
25. **5.3** Add audit logging
26. **6.2** Add caching layer
27. **6.3** Optimize LLM API calls
28. **6.4** Add connection pooling
29. **6.5** Add pagination
30. **7.2** Add setup script

### P3 — Nice to Have (Low Impact or Low Priority)
31. **1.5** Add API versioning
32. **2.5** Remove console.log
33. **3.4** Improve coverage reporting
34. **7.3** Add Makefile
35. **7.4** Add Git hooks
36. **7.5** Add IDE config

---

## Implementation Strategy

### Phase 1: Foundation (Weeks 1-2)
Focus on **P0 items** that enable everything else:
- Set up Docker and CI/CD
- Add code quality tooling
- Optimize database performance

### Phase 2: Core Improvements (Weeks 3-6)
Tackle **P1 items** that improve maintainability:
- Refactor monolithic files
- Add TypeScript and tests
- Improve security and monitoring

### Phase 3: Polish (Weeks 7-10)
Address **P2 items** that improve quality:
- Refactor remaining large files
- Add comprehensive testing
- Optimize performance

### Phase 4: Extras (Ongoing)
Work on **P3 items** as time permits:
- Documentation improvements
- Developer experience enhancements
- Nice-to-have features

---

## Success Metrics

Track these metrics to measure improvement:

| Metric | Current | Target |
|--------|---------|--------|
| Backend test coverage | ~70% | 85% |
| Frontend test coverage | 0% | 70% |
| Largest file size | 6,213 lines | <1,000 lines |
| CI/CD pipeline | None | Fully automated |
| Docker support | None | Full stack |
| TypeScript adoption | 0% | 100% |
| API response time (p95) | Unknown | <500ms |
| Error rate | Unknown | <1% |
| Deployment frequency | Manual | Multiple/day |
| Onboarding time | ~1 hour | <10 minutes |

---

## Conclusion

The Greenlight codebase is **production-ready** but carries technical debt from rapid iteration. The **42 improvements** in this document address:

- **Architecture:** Split monolithic files, add migrations
- **Code Quality:** TypeScript, tests, type hints
- **DevOps:** Docker, CI/CD, monitoring
- **Security:** Headers, rate limiting, validation
- **Performance:** Indexes, caching, optimization
- **Developer Experience:** Documentation, tooling

**Estimated Total Effort:** 10-16 weeks for all items  
**Recommended Approach:** Start with P0 (2 weeks), then P1 (4 weeks), then P2 (4 weeks)

**Immediate Next Steps:**
1. Review this list and adjust priorities based on business needs
2. Assign owners to P0 items
3. Start with Docker and CI/CD (enables everything else)
4. Track progress against success metrics

---

**Document Status:** Complete  
**Next Review:** After P0 items complete  
**Owner:** Engineering Team

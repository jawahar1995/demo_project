# Contributing to Greenlight

Thanks for thinking about contributing. This file covers everything
you need to know to get a change landed cleanly.

## 1. Dev environment

See the [README quick start](README.md#quick-start-local-dev-10-min)
for the canonical install steps. TL;DR:

```bash
cp backend/.env.example backend/.env       # fill the keys
cp frontend/.env.example frontend/.env
cd backend && pip install -r requirements.txt && playwright install chromium
cd ../frontend && yarn install
```

## 2. Branches

- Long-lived: `main` (always deployable).
- Feature branches: `feat/<short-description>`
- Bug fixes: `fix/<short-description>`
- Refactors: `refactor/<short-description>`
- Docs only: `docs/<short-description>`
- Phase work driven by an orchestrator: `phase-N-<short-description>`

Rebase onto `main` before opening a PR. Squash-merge is the default.

## 3. Commit messages

This repo uses a permissive variant of [Conventional Commits](https://www.conventionalcommits.org/).
The automation in the platform writes `auto-commit for <uuid>` lines
for in-flight work; **human-authored commits** should follow:

```
<type>(<scope>): <short summary>

<optional body explaining why, not what>

Refs: #<issue>
```

`<type>` is one of: `feat`, `fix`, `refactor`, `docs`, `chore`,
`test`, `perf`, `build`, `ci`, `revert`. `<scope>` is the touched
subsystem: `backend`, `frontend`, `runner`, `extension`, `infra`,
`docs`, `tests`, etc.

Examples from the actual history:

```
feat(runner): device picker in Run toolbar — apply device presets to test executions
fix(scheduler): force-abort polish — worker-crashed-with-no-steps → aborted
```

## 4. Running tests before opening a PR

Both suites must be at least as green as `main`:

```bash
# Backend
cd backend
pytest tests/ --ignore=tests/stress --tb=no -q

# Frontend
cd frontend
CI=true yarn test --watchAll=false
```

If you're changing the Playwright runner or the executor, also run
the live smoke scripts under `backend/tests/live/` against a local
instance — they're not in pytest because they need real browsers.

## 5. Code style

- **Python**: 4-space indent, PEP 8, type hints on new public functions.
  Imports stdlib → third-party → local. No `print(…)` in library code;
  use the structured logger from `backend/logging_config.py`.
- **JavaScript / JSX**: 2-space indent, ESLint config in
  `frontend/.eslintrc` (via CRA defaults + `react-hooks/recommended`).
  `yarn build` runs the linter — fix warnings before committing.
- **Markdown**: hard wrap around 80 cols where reasonable.

Don't introduce a new dep without justification (and a `requirements.txt`
or `package.json` bump in the same PR).

## 6. PR checklist

Before requesting review:

- [ ] Tests pass locally (counts not worse than `main`).
- [ ] Lint clean (`yarn build` succeeds; `pytest` collects).
- [ ] **No secrets in the diff.** Run
      `git diff main | grep -iE 'password|secret|api[_-]?key|token'`
      and check anything suspicious.
- [ ] `CHANGELOG.md` has an `## [Unreleased]` entry under the right
      sub-section (`Added` / `Changed` / `Fixed` / `Removed` / `Security`).
- [ ] If you touched any API contract (request/response shape, route
      path), update `frontend/src/lib/api.ts` and at least one test.
- [ ] If you touched env vars, both `.env.example` files reflect the
      change (with an inline comment explaining the var).
- [ ] Screenshots / GIFs for any user-visible UI change.

## 7. Licensing of contributions

By submitting a pull request you agree that your contribution is
**dual-licensed under the same terms as the project itself**:

- [Polyform Noncommercial 1.0.0](LICENSE), and
- the commercial license described in [LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md).

This lets the maintainers offer commercial terms covering every line
of code in the repo. If you can't agree to dual-licensing (e.g.
you're contributing on behalf of a company that requires a different
arrangement), open an issue first — we'll work something out, but
please don't open a PR.

No separate CLA signature is required; opening the PR is the
agreement.

## 8. Reporting bugs / requesting features

- **Bug**: open an issue with reproduction steps, expected vs actual
  behaviour, and Greenlight version (top-right of the app → click the
  version pill).
- **Feature**: check [ROADMAP.md](ROADMAP.md) first — it may already
  be queued. If not, open an issue with the user story and rough
  effort estimate.
- **Security vulnerability**: do **not** open a public issue. See
  [SECURITY.md](SECURITY.md).

## 9. Where to find help

Look in this order:

1. [README.md](README.md) and [docs/architecture.md](docs/architecture.md).
2. The structured logs (`/var/log/supervisor/backend.out.log` in the
   container, or your local stdout).
3. The custom Swagger UI at `/api/docs` on the running backend.
4. Open a discussion on the repo.

Thanks for contributing!

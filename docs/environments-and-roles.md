# Environments & multi-role credentials

A project can define named environments (Dev / Staging / Prod), each
with its own URL, auth settings, per-environment variables, and —
since v1.1.0 actually honored at runtime — **multiple credential
roles** (admin / user / qa_lead / …).

## Environments

Project settings → **Environments & Auth**:

- **Default** environment = the project URL + project-level auth.
- Named environments override URL, login URL, selectors, success
  indicator, bearer token — anything left blank falls back to the
  project's values.
- **Activate** an environment to make it the default for runs; or pick
  one per run from the **Run on** selector; or pin branches to
  environments via branch rules (see `commit-testing.md`).
- **Verify login** runs the real login flow headlessly and reports the
  final URL + screenshot before you trust it in CI.

Per-environment variables are reachable in steps as `{{env.KEY}}`.

## Multi-role credentials

Each environment carries a `credentials` list — one entry per role:

| Field | Notes |
|---|---|
| `role` | snake_case, e.g. `admin`, `user`, `qa_lead` |
| `email` / `password` | password encrypted at rest (Fernet) |
| `description` | shown in the UI |

**Choosing the role for a run:** when the selected environment has
roles, an **"As role"** picker appears in the run bar (and
`credential_role` on `POST /execute`). Resolution order:

1. exact role match in `environment.credentials[]`
2. the `user` role as fallback
3. the environment's legacy single `auth_username/password`
4. the project's auth (Default environment)

The runner logs in **once per execution** with the resolved
credentials; all cases in that run share the session. Per-case roles
(`credential_role` on a case) are accepted by the API for forward
compatibility but not yet honored by the runner.

## Test datasets

Project settings → **Test datasets**:

- **Import** CSV/XLSX (row 1 = headers = variable names), or build a
  small table in-app with the **New dataset** grid editor.
- Reference from any case via `dataset_refs: ["valid_users"]` — the
  runner expands one runtime case per row, substituting `{{column}}`
  placeholders in steps.
- Mark a dataset **secret** to encrypt all values at rest and mask
  them on read (secret datasets are not editable in-app — re-import
  to change them).

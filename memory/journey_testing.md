# Phase C — How to verify Journey map + Inspector + force-abort polish

## TL;DR — recipe (5–7 lines for the verification agent)

1. Sign in at `/login` with `admin+greenlight@makerbay.xyz` / `<redacted, see backend/.env>` and open any project that has a generated plan.
2. The Plan tab now shows a **Journey | Graph | List** view toggle (top-left). Default = Journey. Confirm modules render as columns, groups stack vertically, cases are compact rows with priority chips + status dots + tag pills.
3. Click any module / group / case → the right-hand **Inspector pane** updates within 100 ms (4 modes: plan / module / group / case). Type into the rich-text intent field — the save dot cycles **dirty → saving → saved** within ~1 s. Reload — the new value persists.
4. Drag a case from one group to another (HTML5 drag-and-drop) → toast "Case moved". Reload, the case is in its new group. If the drop would create a depends_on cycle, the backend rejects with a clear error toast.
5. Click the amber **"Plan health"** pill in the header → the linter slide-down expands. Switch view to **Graph** or **List** → the existing dep-graph and legacy plan editor render unchanged.
6. Mid-run, force-abort an execution before any case has emitted `step_started` (use a small public URL like `https://the-internet.herokuapp.com/`) → every case_run ends as `aborted`, none as `failed-with-worker-crash` (Phase C polish).
7. Backend smoke: `pytest backend/tests/test_iter37_abort_polish.py tests/test_iter36_phaseB_events.py tests/test_iter35_parallel_scheduler.py` → all 14 pass.

## Acceptance checklist (binary)

| # | Test | Pass |
|---|------|------|
| 1 | Journey is the default Plan tab view; Graph / List toggles still render the legacy experiences | ☐ |
| 2 | Module columns show 5-run pass-rate sparklines for any module with run history | ☐ |
| 3 | Click any node in Journey → Inspector updates within 100 ms (no extra HTTP) | ☐ |
| 4 | Inspector has 4 distinct modes (plan/module/group/case) with the documented fields | ☐ |
| 5 | Editing a Markdown intent field on a case autosaves within 1 s; PATCH lands; reload preserves the value | ☐ |
| 6 | Drag-and-drop reorder a case within a group → persists via POST /move; survives reload | ☐ |
| 7 | Drag-and-drop case across modules → persists; survives reload; updates module column counts | ☐ |
| 8 | Cycle-creating drag is rejected with a toast (`would create a depends_on cycle: …`) | ☐ |
| 9 | URL deep link `?view=journey&select=case:<id>` reloads with that case selected | ☐ |
| 10 | "Copy link" button in the Inspector header writes a deep link to the clipboard | ☐ |
| 11 | Linter pill collapses to a header chip; clicking it expands the legacy linter banner | ☐ |
| 12 | Capture suggestor only appears (header chip) when a case is selected | ☐ |
| 13 | Dep graph + List view still work identically — pure regression | ☐ |
| 14 | Force-abort polish: a force-abort issued before any step_started results in zero `failed-with-worker-crash` cases — all become `aborted` | ☐ |
| 15 | All Phase A + B tests still pass (`pytest tests/test_iter35*.py tests/test_iter36*.py`) | ☐ |
| 16 | Sequential mode (parallelism=1) still produces a valid timeline + journey behaves identically | ☐ |

## Backend unit tests

```
cd /app/backend
python -m pytest tests/test_iter37_abort_polish.py \
                 tests/test_iter36_phaseB_events.py \
                 tests/test_iter35_parallel_scheduler.py -v
```

Expect: **14 passed.**

## Quick API smoke (Phase C endpoints)

```bash
TOKEN=$(curl -sf -X POST $BACKEND/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin+greenlight@makerbay.xyz","password":"<redacted, see backend/.env>"}' \
  | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')

# Update a module's description (Markdown) + icon
curl -sf -X PATCH "$BACKEND/api/projects/$PROJ/modules/$MODULE" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"icon":"🚀","description_md":"**Smoke flow** — checkout, login, dashboard."}'

# Set a case to serial + add an intent + a `produces` var
curl -sf -X PATCH "$BACKEND/api/projects/$PROJ/test-cases/$CASE" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"intent_md":"_Sign up_ a brand-new user.","serial":true,"produces":["user_id"]}'

# Move a case to a different group
curl -sf -X POST "$BACKEND/api/projects/$PROJ/test-cases/$CASE/move" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"target_module_id":"M1","target_group_id":"G2","order":0}'

# Try to create a cycle — expect 400 with "would create a depends_on cycle"
curl -i -X POST "$BACKEND/api/projects/$PROJ/test-cases/$CASE/move" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"target_module_id":"M1","target_group_id":"G_with_a_dep","order":0}'
```

## Things to look out for

- **Markdown editor**: deliberately a textarea + toolbar, NOT tiptap — the user's brief allowed the fallback to keep bundle additions under 200 KB. Renders via a tiny custom md → HTML pass that html-escapes user input first, then re-applies bold / italic / inline code / http(s) links / bulleted lists. No raw HTML rendered, no react-markdown dep added.
- **Drag-and-drop**: native HTML5, no `react-beautiful-dnd` / `@dnd-kit`. Drop zones are typed (`case-row`, `group-body`, `module-bottom`) so the resolver knows the intended target order without ambiguity.
- **Force-abort polish for queued/worker-crashed cases**: `db.case_runs` query in `runner/scheduler.force_abort_execution` walks `failed` runs whose `error` starts with "Worker crashed" AND `step_results == []`, and flips them to `aborted`. Cases that crashed AFTER one or more steps stay `failed` — those are partial runs with real data.
- **Inspector autosave debounce**: 800 ms after the last keystroke, snapshot the merged dirty state and PATCH. If the user keeps typing, the timer resets so we don't fire 100 PATCHes for one paragraph.

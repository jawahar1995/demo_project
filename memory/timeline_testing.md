# Phase B — How to verify the live timeline + narration

## TL;DR — recipe (5–7 lines for the verification agent)

1. Sign in at `/login` with `admin+greenlight@makerbay.xyz` / `<redacted, see backend/.env>`.
2. Open any project → set Parallelism = 4 → generate / load a plan with ≥ 6 independent cases (e.g. against `https://the-internet.herokuapp.com/`) → click **Run all tests**.
3. On the execution page: a **green "Live" pill** appears next to the parallel pill within 1 s. The Gantt-style timeline renders bars as cases start; running bars pulse; multiple lanes overlap visually because of Phase A.
4. The right-rail **Live narration** panel populates with 1-2 sentence summaries of each case as it starts (one per case, present tense, plain English).
5. Click any bar → the existing step-replay drawer scrolls to that case_run (legacy panel still works).
6. While the run is live, force-stop it (Stop ▾ → Force abort) — every running case flips to `aborted` (amber bars) within 10 s, narration emits "Aborted '…' — execution stopped". The pill flips to **Replay (grey)**.
7. Reload the page after the run finishes — the timeline + narration replay from `db.execution_events` (no live data loss).

## Acceptance checklist (binary)

| # | Test | Pass |
|---|------|------|
| 1 | `GET /api/executions/{eid}/events` returns `Content-Type: text/event-stream` and streams events with monotonic `seq` per execution | ☐ |
| 2 | Replay window: a fresh SSE connection on a finished run replays the last ≤ 200 events from `db.execution_events` then sends `replay_complete` | ☐ |
| 3 | A 6-case run at parallelism=4 emits ≥ 6 `case_started`, ≥ 6 `case_finished`, ≥ 18 `step_started`/`step_finished` pairs, exactly 1 `execution_finished`. Verify via `GET /api/executions/{eid}/events-history` | ☐ |
| 4 | Each case generates exactly 1 `narration` event within 5 s of `case_started`. `db.llm_usage.find({kind:"narration"}).count()` increments — OR if no LLM key, the stock fallback `"Running '<name>'."` text appears | ☐ |
| 5 | Timeline UI: one row per concurrent lane, bars correctly coloured (emerald/rose/sky/slate/amber/pulsing-emerald). Click → opens step replay for that case_run | ☐ |
| 6 | Live mode: new bars appear within 2 s of `case_started`. Connection pill shows **Live** (emerald, pulsing) | ☐ |
| 7 | Narration panel: items appear newest-first; manual scroll pauses auto-scroll; "Jump to live · N" badge appears and clears when clicked | ☐ |
| 8 | Force-abort polish: every previously-running case ends as `aborted`, never `failed` (no `error` field). Legit failures with a real error stay `failed` | ☐ |
| 9 | Reload after a run finishes → timeline + narration replay from persisted events. Connection pill shows **Replay** | ☐ |
| 10 | Connection lifecycle: simulate drop (devtools → Network → Offline) → pill flips to **Reconnecting…**, auto-reconnects with backoff 250 ms → 4 s when network restored | ☐ |
| 11 | All Phase A tests still pass (`pytest backend/tests/test_iter35_parallel_scheduler.py`) | ☐ |
| 12 | Sequential mode (parallelism=1): timeline renders one lane only, no overlapping bars | ☐ |

## Backend unit tests

```
cd /app/backend
python -m pytest tests/test_iter36_phaseB_events.py tests/test_iter35_parallel_scheduler.py -v
```

Expect: **13 passed.**

## Quick API smoke (no UI required)

```bash
TOKEN=$(curl -sf -X POST $BACKEND/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin+greenlight@makerbay.xyz","password":"<redacted, see backend/.env>"}' \
  | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')

# Tail the SSE stream of a live execution (read 30 s of events)
curl -sN -m 30 "$BACKEND/api/executions/$EXEC_ID/events" \
  -H "Authorization: Bearer $TOKEN" \
  | head -c 4000

# Pull the JSON event history (handy for assertions)
curl -sf "$BACKEND/api/executions/$EXEC_ID/events-history" \
  -H "Authorization: Bearer $TOKEN" \
  | python -c "import sys,json;d=json.load(sys.stdin);
print('events:', d['count']);
from collections import Counter; print(Counter(e['type'] for e in d['events']))"
```

Expected `Counter` output for a 6-case parallel run, post-completion, at minimum:

```
Counter({'step_started': N, 'step_finished': N,
         'case_started': 6, 'case_finished': 6,
         'narration': 6, 'execution_finished': 1})
```

## Edge cases worth poking

- **Tab-switch**: switching to another tab and back — EventSource auto-reconnects; pill briefly shows `Reconnecting…` then `Live`.
- **Slow consumer**: open 5 SSE connections to the same execution — drop-oldest kicks in at 1000 buffered events per subscriber, neither stalls the publisher nor leaks memory.
- **Long execution** (50+ cases): TTL index on `ts_epoch` keeps the collection bounded; old events purge after 30 days.
- **No LLM key**: narration falls back to the stock string `"Running '<name>'."` — never blocks the run, never errors out.

## Things to look out for

- Browser EventSource doesn't accept Authorization headers — the SSE endpoint is intentionally unauthenticated. Security posture matches the existing screenshot URLs (which are also unauthenticated and served by `execution_id`-scoped paths). If your env requires auth on every API route, swap to a polling-based fallback or a signed query token (out of Phase B scope).
- The pulsing animation on running bars uses inline SVG `<animate>` — works in all evergreen browsers, no CSS conflict with Tailwind's animate utilities.
- Self-heal pass still runs sequentially after the main wave; heal events DO publish via `runner.events.publish_heal_attempt`, but the timeline currently treats healed cases as a post-run colour change (sky), not as a separate timeline lane.

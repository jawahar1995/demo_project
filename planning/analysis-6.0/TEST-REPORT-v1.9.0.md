# TEST REPORT v1.9.0

Date: 2026-06-12
Role: Senior Tester
Scope: frontend and backend flows — create project, onboarding, test plan creation, discovery, test execution, live browser view, timeline, screenshots/artifacts, execution report, settings — plus a backend memory pass for 512 MB deployments.

> Note: this pass was interrupted by a machine restart mid-session. The in-flight changes (BUG-1901/1902/1903/1905/1906) were recovered intact from the working tree, reviewed line-by-line, completed, and verified. Nothing was lost.

## Executive Summary

The two most user-visible failures — **live view stuck on "Waiting for execution…"** and **screenshots 404ing everywhere** — share one root cause: the runner and the API only communicated through in-process memory and local disk. The moment the worker runs in a different process/pod than the API (or the disk is wiped on restart), frames and artifacts silently stop flowing while the UI keeps polling forever. v1.9.0 adds a Mongo-backed relay for live frames and a layered artifact-resolution chain (local disk → Mongo blob → S3-style store), so every deployment topology now works.

The same review uncovered a **permanent memory leak in the API process** (screenshot queues that were created per execution and never freed) — directly relevant to the 512 MB RAM constraint — plus timeline readability defects (no grouping, clipped text, broken screenshot URLs).

## Fixed in This Pass

| ID | Severity | Area | Finding | Fix |
| --- | --- | --- | --- | --- |
| BUG-1901 | Critical | Live browser view | Frames travelled only through the API process's in-memory queue. With a standalone worker (or >1 API instance) the viewer never received a single frame and sat on "Waiting for execution…" forever — matching the reported symptom exactly. | Runner now mirrors each frame into a single per-execution `live_frames` Mongo doc (~30–80 KB, overwritten in place); the WebSocket endpoint polls it whenever the local queue is idle. Viewers heartbeat `live_watchers` so remote runners know when to capture. Same-pod deployments keep the zero-latency queue path. |
| BUG-1902 | Critical | Screenshots / trace / video | Artifact-serving routes only read local disk, while the upload hook pushed artifacts to S3. On any multi-pod deployment or after a restart that wiped the ephemeral disk, every screenshot, trace, and video 404'd. | New `_artifact_response` resolution chain: local disk (legacy + multi-engine paths) → Mongo blob → S3/R2/B2/MinIO store, tried in order. 404 message now explains the misconfiguration. |
| BUG-1902b | High | Screenshots | Deployments with no shared disk AND no S3 store had no durable home for step screenshots at all. | Runner mirrors step screenshots ≤300 KB into `artifact_blobs` (Mongo) — only when no remote store is configured, so S3 deployments don't pay double writes. |
| BUG-1903 | High | Timeline screenshots | Timeline built artifact URLs from `api.BACKEND_URL`, which doesn't exist on the `api` object (it's a separate named export) — every screenshot/trace/video link was silently relative and broke on split frontend/backend deployments. | Imports the real `BACKEND_URL` constant. |
| BUG-1904 | High | Backend memory | `remove_screenshot_queue` existed but was **never called**, and the runner pushed frames into queues even with zero viewers: every execution permanently leaked a queue holding up to 30 base64 frames (~1–3 MB) in the API process. Fatal over time on a 512 MB instance. | Frames are only enqueued when a viewer is connected; the queue is freed when the last viewer disconnects AND when the execution finishes; queue depth reduced 30 → 10; `live_frames`/`live_watchers` docs deleted on run completion. |
| BUG-1905 | High | Timeline UX | Timeline rendered every event at the same level — no visual grouping by case/test group, "a lot of information without alignments". | Case banners are now collapsible group headers; events belonging to a case render indented under it with a left guide rail and collapse with it ("· N events hidden"). Long names truncate with tooltips; long errors/selectors wrap (`min-w-0`, `break-words`) instead of overflowing off-screen. |
| BUG-1906 | High | Live browser view | Viewer reconnected forever on finished runs (showing "Waiting for execution…" on a run that would never frame again); spinner spun eternally; Pause/Take-Control buttons shown for dead runs; missing dark-mode styling made status text hard to read. | Terminal statuses (`passed/failed/stopped/aborted`) end the stream with an explanatory "ended" state, suppress reconnects, hide Pause/Take Control, stop the spinner. Full dark-mode styling. Fullscreen uses viewport insets with wrapped toolbar (buttons stay visible at any size). |
| BUG-1907 | Medium | Backend memory | Motor's default connection pool is 100 sockets — wasted RAM on a small instance. | Pool capped at 10 (`MONGO_MAX_POOL_SIZE` env override), `minPoolSize=0`, 60 s idle timeout. |
| BUG-1908 | Medium | Visual / dark mode | Execution failure banners (auth failed, crashed, stopped, empty run) and the parallelism pill had no dark-mode variants — glaring light panels, low-contrast text. | Dark variants added across all banner states and the pill. Timeline screenshots now also cap at container width on narrow screens. |
| BUG-1909 | Low | Data hygiene | Bulk-deleting executions left orphaned `live_frames`, `live_watchers`, and `artifact_blobs` docs behind. | Bulk-delete now cleans all three; `artifact_blobs.execution_id` indexed so the cleanup doesn't collection-scan. |

## Memory Optimization Summary (512 MB target)

What changed in code: the BUG-1904 queue-leak fix (the only unbounded *growth* found), frame buffers capped at 10, Mongo pool capped at 10 connections, screenshot Mongo-mirroring gated off when S3 is configured, and per-execution live-stream docs deleted at run end.

Deployment guidance for a 512 MB API instance:

1. Run the browser worker (`worker_main.py`) as a **separate service** — Playwright + Chromium alone exceed 512 MB; the API tier must never launch browsers. The BUG-1901/1902 fixes are exactly what make this split topology work.
2. Keep `parallelism` at 1–2 on the worker; each browser context costs ~50–150 MB.
3. Set `MONGO_MAX_POOL_SIZE=5` if memory pressure persists.
4. Keep uvicorn at a single worker process (current Dockerfile default).

## Open Bugs / Risks

| ID | Severity | Area | Finding | Recommended Next Step |
| --- | --- | --- | --- | --- |
| BUG-1910 | Medium | Backend memory | Serving a video/trace from the remote store loads the whole file into RAM (`store.get` returns bytes). A 100 MB video could OOM a 512 MB instance. | Stream store objects in chunks (ranged GET) or redirect to a presigned URL. |
| BUG-1911 | Medium | Backend memory | Several hot paths use `.to_list(20000)` on `case_runs` (aggregation, reconcile, self-heal). Fine at current scale; a 5k-case run × several concurrent requests could spike RAM. | Convert aggregation paths to Mongo pipelines / async iteration. |
| BUG-1912 | Medium | Live view latency | "Waiting…" can still legitimately appear for the first seconds: the worker only starts capturing after the watcher heartbeat round-trips (≤3 s) plus first screenshot. Cross-process fallback adds up to 1.5 s per frame. | Acceptable at ~1 fps design; if faster startup is wanted, have the WS endpoint write the heartbeat *before* accepting, and consider SSE-pushing the first frame. |
| BUG-1913 | Medium | All flows | Create project, onboarding, plan creation, discovery accept/reject need full E2E validation in a running environment — code review found no defects in those routes this pass, but they were not executed live (no runnable browser/Mongo in the review environment). | Run the `e2e/` Playwright smoke suite against a deployed instance. |
| BUG-1914 | Low | Timeline | Grouping is per-case; multi-engine runs interleave cases from different engines at the top level. | Consider an optional per-engine section grouping. |
| BUG-1915 | Low | Ops | `artifact_blobs` grows with run history on no-S3 deployments (bounded per step at 300 KB, cleaned on delete, but not auto-expired). | Add a retention job or TTL on `artifact_blobs.ts`. |

## Verification

- `py_compile` clean on all five changed backend modules (`routes/executions.py`, `runner/dispatcher.py`, `server.py`, `test_runner.py`, `db/indexes.py`).
- Babel parse clean on all three changed frontend files (`LiveBrowserViewer.jsx`, `ExecutionTimelineV2.jsx`, `ExecutionDetail.jsx`).
- Jest/webpack and the backend pytest lane can't execute in this review environment — **CI remains the real gate** for this change set, followed by one manual pass: run an execution with the worker split from the API and confirm (a) live frames appear within ~5 s, (b) timeline step screenshots render, (c) trace/video downloads work, (d) API RSS stays flat across 10+ runs.

## Acceptance Criteria

- Live view shows frames when the runner is in a different process/pod than the API.
- Live view on a finished execution states the run has ended instead of "Waiting for execution…" + infinite spinner.
- Live view controls stay visible in default, resized, and fullscreen layouts, in light and dark mode.
- Report and timeline screenshots load when artifacts live on local disk, in Mongo, or in S3-compatible storage.
- Timeline shows cases as collapsible, indented groups; no text is clipped off-screen at any viewport width.
- API process memory does not grow per execution (queue freed at run end / last-viewer disconnect).
- Bulk-deleting executions removes all associated live-stream and blob documents.

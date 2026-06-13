# Phase H-3b — Scaling Runbook

Greenlight v1.50+ supports horizontal scale via a Mongo-backed
execution queue + dedicated worker pods. The API pod (FastAPI) and
the worker pods (`worker_main.py`) share Mongo + the configured
ArtifactStore (H-3a). This document explains the two modes, the env
vars, and a docker-compose example for a 1 API + 2 worker setup.

## Modes

| Mode                     | When to use                                   | Behaviour                                                                                                |
|--------------------------|-----------------------------------------------|----------------------------------------------------------------------------------------------------------|
| **Embedded** (default)   | Single-pod dev / preview / small SaaS         | The API process itself runs an in-process `WorkerLoop` that drains the queue. `EMBEDDED_WORKER=true`. |
| **Multi-pod**            | Prod / customer who needs >1 box of capacity  | API pod only enqueues. One or more `worker_main.py` pods claim + execute. `EMBEDDED_WORKER=false`.    |

**Backward-compat contract:** with `EMBEDDED_WORKER` unset (or
`true`), behaviour is bit-for-bit identical to pre-H-3b. The queue
collection IS still written (so `/api/admin/workers` shows accurate
data), but the in-process worker drains it within 1 second, so
`POST /execute` → "running" feels instant just like before.

## Required env vars

| Var                              | Required where             | Notes                                                          |
|----------------------------------|----------------------------|----------------------------------------------------------------|
| `MONGO_URL`                      | API + workers              | Same cluster for both tiers.                                   |
| `DB_NAME`                        | API + workers              | Same DB.                                                       |
| `EMBEDDED_WORKER`                | API                        | `false` in multi-pod prod; defaults to `true`.                 |
| `WORKER_PARALLELISM`             | API (embedded) + workers   | Concurrent cases per worker. Default 4. Hard cap 16.           |
| `S3_BUCKET` (+ R/A/S/E vars)     | API + workers, in multi-pod| **Required for multi-pod** — workers can't share local disk.   |
| `GRACEFUL_TIMEOUT_SEC`           | workers                    | SIGTERM grace period before force-exit. Default 30s.           |
| `WORKER_LOG_LEVEL`               | workers                    | `INFO` default.                                                |

## Step-by-step: run a worker locally

```bash
# In a separate shell from the API
cd /app
EMBEDDED_WORKER=false python backend/worker_main.py
```

The worker:
1. Connects to Mongo (`MONGO_URL` / `DB_NAME` from env).
2. Calls `ensure_indexes(db)` (idempotent — same as API startup).
3. Registers itself in `db.workers` with a unique `worker_id`.
4. Heartbeats every 15s.
5. Polls `execution_queue` every 1s for unclaimed rows.
6. Atomically claims one via `find_one_and_update` (race-safe).
7. Dispatches to `test_runner.execute_test_plan(...)`.
8. Heartbeats the claim while the case runs.
9. On case completion, marks the queue row `status: completed`.
10. On SIGTERM/SIGINT, finishes the in-flight case then exits clean.

## docker-compose example (1 API + 2 workers + MongoDB + MinIO)

```yaml
version: "3.9"
services:
  mongo:
    image: mongo:7
    command: ["--replSet", "rs0"]  # change streams require replica set
    volumes: ["mongo-data:/data/db"]

  minio:
    image: minio/minio:latest
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: greenlight
      MINIO_ROOT_PASSWORD: greenlight-secret
    volumes: ["minio-data:/data"]
    ports: ["9000:9000", "9001:9001"]

  api:
    image: greenlight:latest
    command: ["sudo", "supervisorctl", "start", "backend"]
    environment:
      MONGO_URL: mongodb://mongo:27017/?replicaSet=rs0
      DB_NAME: greenlight
      EMBEDDED_WORKER: "false"          # API does NOT process queue
      S3_BUCKET: greenlight-artifacts
      S3_REGION: us-east-1
      S3_ACCESS_KEY: greenlight
      S3_SECRET_KEY: greenlight-secret
      S3_ENDPOINT_URL: http://minio:9000
    ports: ["8001:8001"]
    depends_on: ["mongo", "minio"]

  worker-1:
    image: greenlight:latest
    command: ["python", "backend/worker_main.py"]
    environment:
      MONGO_URL: mongodb://mongo:27017/?replicaSet=rs0
      DB_NAME: greenlight
      WORKER_PARALLELISM: "4"
      S3_BUCKET: greenlight-artifacts
      S3_REGION: us-east-1
      S3_ACCESS_KEY: greenlight
      S3_SECRET_KEY: greenlight-secret
      S3_ENDPOINT_URL: http://minio:9000
    depends_on: ["mongo", "minio"]

  worker-2:
    extends: { service: worker-1 }       # same image+env, second replica

volumes:
  mongo-data: {}
  minio-data: {}
```

Scale workers with `docker compose up --scale worker-1=N`.

## Recommended sizing (rough starting point)

| Tier               | CPU      | RAM    | Notes                                                          |
|--------------------|----------|--------|----------------------------------------------------------------|
| API                | 1 vCPU   | 1 GiB  | HTTP only, no Playwright.                                      |
| Worker (4 paral.)  | 2 vCPU   | 4 GiB  | Playwright + 3 browser engines. Memory dominated by Chromium.  |
| MongoDB            | 1 vCPU   | 2 GiB  | Use a managed replica set (Atlas free tier works for dev).     |
| MinIO / S3         | -        | -      | Bandwidth dominated. Use managed AWS S3 / R2 in prod.          |

For ~20 parallel cases at peak: API + 5 workers × 4 parallelism = 20.

## Force-abort across pods

`POST /api/executions/{eid}/control?action=stop&force=true` now:

1. Local-pod: calls `force_abort_execution(db, eid)` — kills the
   in-process asyncio.gather + closes Playwright Browsers (legacy
   single-pod behaviour, unchanged).
2. Cross-pod: writes `force_abort: true` on the `executions` doc.
   Workers on OTHER pods poll this flag every 2 seconds; when they
   see it they cancel their case, close their Browsers, mark
   case_runs `aborted`, release the queue claim. Total latency
   ≤ 2 s + however long the current Playwright API call takes to
   return.

## Mongo change streams (SSE event fan-out)

If the connected Mongo is a **replica set** (or sharded cluster),
Greenlight tails `execution_events` via `db.execution_events.watch()`
so a client connected to API-pod-1 sees events published by
worker-pod-2 with sub-second latency. On a **standalone** Mongo
(change streams unavailable), Greenlight transparently falls back
to a 1-second polling loop on the same collection. The startup log
emits which mode is active:

```
[H-3b] execution_events fan-out: change-streams  (replica set detected)
[H-3b] execution_events fan-out: polling (1s)    (standalone Mongo)
```

For multi-pod prod **strongly prefer a replica set** — change
streams are <100ms latency vs ~500ms average for polling.

## Operational checks (after deploy)

```bash
# Worker pool snapshot (admin-only)
curl -s -H "Authorization: Bearer $ADMIN_JWT" $BACKEND/api/admin/workers | jq

# Expected with 2 worker pods:
#   { "alive_worker_count": 2,
#     "total_parallelism": 8,
#     "queue_depth": 0,
#     "embedded_worker_mode": false,
#     "workers": [
#       { "id": "wrk_<host>_<pid>_<rand>", "parallelism": 4, ... },
#       { ... }
#     ] }
```

## Rollback

The queue + worker layer is non-destructive. To roll back to pre-H-3b:
1. Set `EMBEDDED_WORKER=true` (the default).
2. Stop any external worker pods.
3. The API pod's in-process WorkerLoop continues to drain the queue.
   Behaviour is identical to pre-H-3b.

Queue + workers collections are safe to drop if you want to fully
revert, but doing so loses any in-flight execution claims.

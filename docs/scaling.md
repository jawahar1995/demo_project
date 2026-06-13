# Scaling Greenlight — workers, browser sandboxes, queue priority

Greenlight's execution tier is a Mongo-backed queue drained by worker
loops. v1.1.0 adds three knobs that make a single deployment absorb
bursts and prioritize paying users — before you ever need multi-pod.

## Autoscaling worker pool (embedded mode, the default)

The API process maintains between `WORKER_POOL_MIN` and
`WORKER_POOL_MAX` worker loops:

- **Scale up** when queued executions exist and every loop is at its
  parallelism cap.
- **Scale down** when the queue is empty and a loop above the floor
  has been idle ~2 minutes.

```bash
WORKER_POOL_MIN=1        # floor (default 1)
WORKER_POOL_MAX=3        # ceiling (default 3) — "N ready workers"
WORKER_PARALLELISM=4     # concurrent executions per loop (1-16)
```

Each loop registers in **Settings → Workers**, so you can watch the
pool breathe. For true horizontal scale, set `EMBEDDED_WORKER=false`
and run `worker_main.py` replicas — each pod is one loop; the queue,
heartbeats, and stale-claim recovery already handle N pods.

## Warm browser sandboxes

Headless Chromium instances are pre-launched and kept on standby, so
an execution starts in milliseconds instead of paying a cold launch:

```bash
BROWSER_POOL_SIZE=2          # warm standby count (0 disables)
BROWSER_POOL_ENABLED=true
```

Browsers are scrubbed between runs (all contexts closed — cookies,
storage, pages) and discarded on disconnect. The pool applies to
headless Chromium only; firefox/webkit and interactive (VNC) runs
launch on demand.

## Queue priority for PRO

Execution-queue rows carry a `priority`. **PRO subscribers' runs are
claimed before free-tier runs** when capacity is constrained; within a
tier the order stays strictly first-in-first-out. Free runs are never
rejected — they queue and run as slots free up. (Per-deployment
licensing is unchanged: this is scheduling fairness, not metering.)

## Capacity model

Effective concurrent executions = `loops × WORKER_PARALLELISM`
(each execution additionally parallelizes its cases up to the
project's own `parallelism`, max 16). When demand exceeds capacity,
executions wait in the queue — the admin Workers panel shows depth,
in-progress count, and the oldest queued run.

"""Phase H-3b — standalone worker entrypoint.

Run with:

    python /app/backend/worker_main.py

OR via supervisor / docker-compose as a separate service from the
FastAPI API tier. Shares Mongo + the configured ArtifactStore with
the API. Polls `execution_queue`, claims an execution row, runs
`test_runner.execute_test_plan(...)`, then releases the claim.

Configuration (env):
  MONGO_URL              — required (same as API tier)
  DB_NAME                — required
  S3_BUCKET / S3_REGION / S3_ACCESS_KEY / S3_SECRET_KEY /
    S3_ENDPOINT_URL      — required for multi-pod (so workers can
                           share artifacts with the API). For dev
                           on a single host you can omit them; the
                           worker writes to LocalDisk, the API on
                           the same host reads the same disk.
  WORKER_PARALLELISM=4   — concurrent case_runs per worker
  GRACEFUL_TIMEOUT_SEC=30— how long to wait for in-flight cases
                           on SIGTERM before forcing exit

Graceful shutdown on SIGTERM / SIGINT: finishes the in-flight case,
releases the queue claim, deregisters from `workers`, exits.
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env")
except Exception:  # noqa: BLE001
    pass

logging.basicConfig(
    level=os.environ.get("WORKER_LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("greenlight.worker")


def _parallelism() -> int:
    try:
        return max(1, min(16, int(os.environ.get("WORKER_PARALLELISM") or "4")))
    except ValueError:
        return 4


async def run_worker(stop_event: asyncio.Event | None = None) -> None:
    """Boot a single WorkerLoop, register it, and pump the queue until
    `stop_event` is set (or SIGTERM is received). Used by both the
    CLI entrypoint and the test suite."""
    from motor.motor_asyncio import AsyncIOMotorClient
    from runner.queue import WorkerLoop, ensure_indexes

    mongo_url = os.environ["MONGO_URL"]
    db_name = os.environ["DB_NAME"]
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]
    await ensure_indexes(db)

    loop = WorkerLoop(
        db,
        parallelism=_parallelism(),
        embedded=False,
    )
    logger.info(
        "worker booting: id=%s mongo=%s db=%s parallelism=%d",
        loop.worker_id, mongo_url.split("@")[-1], db_name, _parallelism(),
    )

    if stop_event is not None:
        async def _watch_stop():
            await stop_event.wait()
            loop.stop()
        asyncio.create_task(_watch_stop())

    try:
        await loop.start()
    finally:
        client.close()


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    def _trigger(signum, _frame):
        logger.warning("worker received signal %s — shutting down gracefully", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _trigger)
    signal.signal(signal.SIGINT, _trigger)


def main() -> int:
    if "MONGO_URL" not in os.environ or "DB_NAME" not in os.environ:
        print("FATAL: MONGO_URL + DB_NAME env vars are required for the worker.",
              file=sys.stderr)
        return 2
    stop = asyncio.Event()
    _install_signal_handlers(stop)
    try:
        asyncio.run(run_worker(stop))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

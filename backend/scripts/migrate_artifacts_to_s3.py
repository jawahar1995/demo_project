"""Phase H-3a — Migrate local-disk artifacts to S3.

Walks /app/backend/storage/screenshots/ and uploads every artifact to
the configured S3 bucket, preserving the existing key shape:

    executions/<eid>/[<engine>/]<cid>/screenshots/step_NN.png
    executions/<eid>/[<engine>/]<cid>/video.webm
    executions/<eid>/[<engine>/]<cid>/trace.zip

Idempotent — skips keys already present in S3 (head_object check).
Writes a manifest at /app/backend/storage/_migration_manifest.json so
re-runs are O(touched-files) instead of O(total-files).

Usage:
    python /app/backend/scripts/migrate_artifacts_to_s3.py --dry-run
    python /app/backend/scripts/migrate_artifacts_to_s3.py            # real

Operator MUST run this manually. NOT invoked at startup — uploading
GBs of historical artifacts during a deploy would block the rolling
release.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Make backend/ importable when this script is invoked directly.
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
except Exception:  # noqa: BLE001
    pass

from artifacts.store import (  # noqa: E402
    LOCAL_ROOT, LocalDiskStore, S3Store, get_store,
)

MANIFEST_PATH = BACKEND / "storage" / "_migration_manifest.json"


def _load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text())
        except Exception:  # noqa: BLE001
            return {"uploaded": {}, "version": 1}
    return {"uploaded": {}, "version": 1}


def _save_manifest(m: dict) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(m, indent=2))


def _iter_local_artifacts() -> list[tuple[Path, str]]:
    """Yield `(local_path, s3_key)` pairs for every artifact under the
    LocalDiskStore root. The s3_key is the path RELATIVE to the root
    (matches `executions/<eid>/[<engine>/]<cid>/<file>`)."""
    out: list[tuple[Path, str]] = []
    if not LOCAL_ROOT.exists():
        return out
    for p in LOCAL_ROOT.rglob("*"):
        if not p.is_file():
            continue
        if p.name == "_migration_manifest.json":
            continue
        rel = p.relative_to(LOCAL_ROOT).as_posix()
        # Prepend `executions/` so the S3 layout matches the documented
        # H-3a key shape and we never collide with future top-level
        # buckets (logs/, reports/, etc).
        if not rel.startswith("executions/"):
            rel = f"executions/{rel}"
        out.append((p, rel))
    return out


async def migrate(dry_run: bool = False, limit: Optional[int] = None) -> dict:
    store = get_store()
    if not isinstance(store, S3Store):
        # Even when S3 isn't configured, surface what the migration
        # WOULD do so operators can dry-run before configuring keys.
        files = _iter_local_artifacts()
        print(
            "[migrate] No S3 backend configured (S3_BUCKET env var missing). "
            "Migration is a no-op. Set S3_BUCKET / S3_REGION / "
            "S3_ACCESS_KEY / S3_SECRET_KEY (and optionally S3_ENDPOINT_URL) "
            "and re-run.",
        )
        print(f"[migrate] dry-run: would have scanned {LOCAL_ROOT}")
        print(f"[migrate] files found locally: {len(files)} "
              f"(once S3 is configured these would be uploaded; "
              f"manifest path: {MANIFEST_PATH})")
        for p, key in files[:5]:
            print(f"  (preview)  {key}  ({p.stat().st_size} bytes)")
        if len(files) > 5:
            print(f"  … and {len(files) - 5} more files")
        return {"status": "noop", "reason": "no-s3", "uploaded": 0, "skipped": 0, "files": len(files)}

    manifest = _load_manifest()
    uploaded_keys: set[str] = set(manifest.get("uploaded", {}).keys())
    files = _iter_local_artifacts()
    total = len(files)
    print(f"[migrate] scanning {LOCAL_ROOT}: {total} files; manifest has "
          f"{len(uploaded_keys)} already-uploaded")

    if limit is not None:
        files = files[:limit]

    uploaded = 0
    skipped = 0
    failed = 0
    started_at = datetime.now(timezone.utc).isoformat()

    for i, (local_path, key) in enumerate(files):
        if key in uploaded_keys:
            skipped += 1
            continue
        if dry_run:
            print(f"  [{i + 1:>5}/{total}] DRY-RUN would upload: {key}  "
                  f"({local_path.stat().st_size} bytes)")
            uploaded += 1
            continue
        try:
            already = await store.exists(key)
            if already:
                skipped += 1
                manifest["uploaded"][key] = {
                    "skipped": "already-in-s3",
                    "at": datetime.now(timezone.utc).isoformat(),
                }
                continue
            await store.put_file(local_path, key)
            uploaded += 1
            manifest["uploaded"][key] = {
                "size": local_path.stat().st_size,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
            }
            if uploaded % 20 == 0:
                _save_manifest(manifest)
                print(f"  [{i + 1:>5}/{total}] uploaded {uploaded} so far; saved manifest")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  [!] FAILED {key}: {e}")

    if not dry_run:
        _save_manifest(manifest)
    summary = {
        "status": "ok" if failed == 0 else "partial",
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "total_files": total,
        "uploaded": uploaded,
        "skipped": skipped,
        "failed": failed,
        "manifest_path": str(MANIFEST_PATH) if not dry_run else None,
        "dry_run": dry_run,
    }
    print(f"\n[migrate] done: files={total} uploaded={uploaded} "
          f"skipped={skipped} failed={failed} manifest={summary['manifest_path']}")
    return summary


def main() -> int:
    p = argparse.ArgumentParser(description="Migrate local artifacts to S3.")
    p.add_argument("--dry-run", action="store_true",
                   help="Show what would be uploaded; touch nothing.")
    p.add_argument("--limit", type=int, default=None,
                   help="Stop after N files (debugging).")
    args = p.parse_args()
    result = asyncio.run(migrate(dry_run=args.dry_run, limit=args.limit))
    return 0 if result.get("status") in ("ok", "noop") else 1


if __name__ == "__main__":
    sys.exit(main())

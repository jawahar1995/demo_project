"""Phase H-3a — Artifact storage abstraction.

ALL screenshot / video / trace.zip artifacts produced by the
Playwright runner flow through this module. Two backends:

  * LocalDiskStore  — current behaviour. Reads/writes
    /app/backend/storage/{execution_id}/[engine/]{case_id}/<file>.
    `signed_url` returns a relative API path that the existing
    FastAPI routes already serve.

  * S3Store — uses aioboto3 with any S3-API-compatible backend:
    AWS S3, Cloudflare R2, Backblaze B2, MinIO (dev), GCS via the
    XML API. Reads `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`
    (optional, for MinIO/R2), `S3_ACCESS_KEY`, `S3_SECRET_KEY`.

The factory `get_store()` reads env vars exactly once per process
(cached) and returns the right backend. Zero env vars → LocalDisk
(preserves the pre-H-3a behaviour exactly).

H-3a does NOT change how Playwright writes files. Playwright keeps
writing to local disk because it needs a real filesystem path; an
OPTIONAL post-run hook then uploads those files to S3 via
`store.put_file(local_path, key)`. With S3 unconfigured the hook
is a no-op.
"""
from __future__ import annotations

import asyncio
import io
import logging
import mimetypes
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, BinaryIO, Optional, Union

logger = logging.getLogger("greenlight.artifacts.store")

# Local-disk storage root — same path runner/artifacts.py uses.
LOCAL_ROOT = Path(__file__).parent.parent / "storage" / "screenshots"


# ============================================================
# Abstract base
# ============================================================

class ArtifactStore(ABC):
    """Async storage abstraction for case-run artifacts.

    `key` is a slash-separated path like:
      executions/{eid}/{engine}/{cid}/screenshots/{step_i}.png
      executions/{eid}/{engine}/{cid}/video.webm
      executions/{eid}/{engine}/{cid}/trace.zip
    """

    backend: str = "abstract"

    @abstractmethod
    async def put(self, key: str, content: Union[bytes, BinaryIO], content_type: Optional[str] = None) -> str: ...

    @abstractmethod
    async def put_file(self, local_path: Union[str, Path], key: str, content_type: Optional[str] = None) -> str: ...

    @abstractmethod
    async def get(self, key: str) -> bytes: ...

    @abstractmethod
    async def signed_url(self, key: str, expires: int = 900) -> str: ...

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    async def health_check(self) -> dict:
        """Round-trip a tiny test object so admins can verify the
        backend in the Settings UI."""
        probe_key = "_health/probe.txt"
        try:
            payload = b"greenlight-h3a-probe"
            await self.put(probe_key, payload, content_type="text/plain")
            roundtrip = await self.get(probe_key)
            await self.delete(probe_key)
            return {"ok": roundtrip == payload, "backend": self.backend}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "backend": self.backend, "error": str(e)}


# ============================================================
# LocalDiskStore
# ============================================================

class LocalDiskStore(ArtifactStore):
    """Filesystem-backed store. Maps keys onto LOCAL_ROOT/<key>.

    `signed_url` returns a relative app URL (`/api/storage/local/<key>`)
    that the existing static-file endpoint serves. We don't sign here
    because LocalDisk has no out-of-process leak risk — the file is
    behind FastAPI auth.
    """

    backend = "local"

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root else LOCAL_ROOT
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        # Reject absolute paths and `..` escapes.
        key = (key or "").lstrip("/")
        if ".." in key.split("/"):
            raise ValueError(f"Invalid key (parent-dir escape): {key!r}")
        return self.root / key

    async def put(self, key: str, content: Union[bytes, BinaryIO], content_type: Optional[str] = None) -> str:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, (bytes, bytearray)):
            await asyncio.to_thread(path.write_bytes, bytes(content))
        else:
            data = content.read()
            await asyncio.to_thread(path.write_bytes, data)
        return key

    async def put_file(self, local_path: Union[str, Path], key: str, content_type: Optional[str] = None) -> str:
        dst = self._resolve(key)
        src = Path(local_path)
        if not src.exists():
            raise FileNotFoundError(f"Source file missing: {src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        # If src and dst resolve to the same file, no-op (the
        # Playwright runner already wrote it to the right place).
        try:
            if src.resolve() == dst.resolve():
                return key
        except Exception:  # noqa: BLE001 — fall through to the copy path
            logger.debug("src/dst resolve comparison failed — copying anyway", exc_info=True)

        def _copy() -> None:
            import shutil
            shutil.copyfile(str(src), str(dst))

        await asyncio.to_thread(_copy)
        return key

    async def get(self, key: str) -> bytes:
        path = self._resolve(key)
        if not path.exists():
            raise FileNotFoundError(key)
        return await asyncio.to_thread(path.read_bytes)

    async def signed_url(self, key: str, expires: int = 900) -> str:
        # The LocalDisk-backed read path is served via existing FastAPI
        # routes (auth-gated). Hand back a relative app URL — callers
        # who need an absolute URL prefix with REACT_APP_BACKEND_URL.
        return f"/api/storage/local/{key.lstrip('/')}"

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._resolve(key).exists)

    async def delete(self, key: str) -> None:
        path = self._resolve(key)
        if path.exists():
            await asyncio.to_thread(path.unlink)


# ============================================================
# S3Store (aioboto3)
# ============================================================

class S3Store(ArtifactStore):
    """S3-API-compatible store. Works with AWS S3, Cloudflare R2,
    Backblaze B2, MinIO (dev), GCS XML API.

    Required env: S3_BUCKET, S3_REGION, S3_ACCESS_KEY, S3_SECRET_KEY.
    Optional env: S3_ENDPOINT_URL (set for non-AWS — MinIO/R2/B2).
    """

    backend = "s3"

    def __init__(
        self,
        bucket: str,
        region: str,
        access_key: str,
        secret_key: str,
        endpoint_url: Optional[str] = None,
    ) -> None:
        self.bucket = bucket
        self.region = region
        self.access_key = access_key
        self.secret_key = secret_key
        self.endpoint_url = endpoint_url

    def _session(self):
        # Imported lazily so projects that never set S3_* env vars
        # don't pay the import cost or care if aioboto3 is missing.
        import aioboto3
        return aioboto3.Session(
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name=self.region,
        )

    def _client_kwargs(self) -> dict:
        kw: dict[str, Any] = {"region_name": self.region}
        if self.endpoint_url:
            kw["endpoint_url"] = self.endpoint_url
        return kw

    async def put(self, key: str, content: Union[bytes, BinaryIO], content_type: Optional[str] = None) -> str:
        ct = content_type or self._guess_content_type(key)
        body = content if isinstance(content, (bytes, bytearray)) else content.read()
        async with self._session().client("s3", **self._client_kwargs()) as s3:
            await s3.put_object(
                Bucket=self.bucket, Key=key, Body=body, ContentType=ct,
            )
        return key

    async def put_file(self, local_path: Union[str, Path], key: str, content_type: Optional[str] = None) -> str:
        ct = content_type or self._guess_content_type(key)
        async with self._session().client("s3", **self._client_kwargs()) as s3:
            await s3.upload_file(
                Filename=str(local_path),
                Bucket=self.bucket,
                Key=key,
                ExtraArgs={"ContentType": ct} if ct else None,
            )
        return key

    async def get(self, key: str) -> bytes:
        async with self._session().client("s3", **self._client_kwargs()) as s3:
            resp = await s3.get_object(Bucket=self.bucket, Key=key)
            async with resp["Body"] as stream:
                return await stream.read()

    async def signed_url(self, key: str, expires: int = 900) -> str:
        async with self._session().client("s3", **self._client_kwargs()) as s3:
            return await s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=expires,
            )

    async def exists(self, key: str) -> bool:
        try:
            async with self._session().client("s3", **self._client_kwargs()) as s3:
                await s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def delete(self, key: str) -> None:
        async with self._session().client("s3", **self._client_kwargs()) as s3:
            await s3.delete_object(Bucket=self.bucket, Key=key)

    @staticmethod
    def _guess_content_type(key: str) -> str:
        ct, _ = mimetypes.guess_type(key)
        return ct or "application/octet-stream"


# ============================================================
# Factory
# ============================================================

_STORE_SINGLETON: Optional[ArtifactStore] = None
_STORE_LOCK = asyncio.Lock()


def _read_s3_env() -> Optional[dict]:
    bucket = os.environ.get("S3_BUCKET")
    if not bucket:
        return None
    region = os.environ.get("S3_REGION") or "us-east-1"
    access = os.environ.get("S3_ACCESS_KEY") or os.environ.get("AWS_ACCESS_KEY_ID")
    secret = os.environ.get("S3_SECRET_KEY") or os.environ.get("AWS_SECRET_ACCESS_KEY")
    endpoint = os.environ.get("S3_ENDPOINT_URL")
    if not access or not secret:
        logger.warning(
            "S3_BUCKET set (%s) but S3_ACCESS_KEY/S3_SECRET_KEY missing — "
            "falling back to LocalDiskStore.", bucket,
        )
        return None
    return {
        "bucket": bucket, "region": region,
        "access_key": access, "secret_key": secret,
        "endpoint_url": endpoint,
    }


def get_store() -> ArtifactStore:
    """Return the singleton ArtifactStore for this process. Reads env
    vars on first call; subsequent calls return the cached instance."""
    global _STORE_SINGLETON
    if _STORE_SINGLETON is not None:
        return _STORE_SINGLETON
    cfg = _read_s3_env()
    if cfg:
        try:
            _STORE_SINGLETON = S3Store(**cfg)
            logger.info(
                "ArtifactStore: S3 backend configured (bucket=%s region=%s endpoint=%s)",
                cfg["bucket"], cfg["region"], cfg.get("endpoint_url"),
            )
            return _STORE_SINGLETON
        except Exception:  # noqa: BLE001
            logger.exception("Failed to initialise S3Store — falling back to LocalDisk")
    _STORE_SINGLETON = LocalDiskStore()
    logger.info("ArtifactStore: LocalDisk backend (S3_* env vars unset)")
    return _STORE_SINGLETON


def reset_store_for_tests() -> None:
    """Drop the cached singleton — used by tests that monkeypatch env."""
    global _STORE_SINGLETON
    _STORE_SINGLETON = None


def storage_info() -> dict:
    """Read-only snapshot for the Settings UI."""
    store = get_store()
    if isinstance(store, S3Store):
        return {
            "backend": "s3",
            "bucket": store.bucket,
            "region": store.region,
            "endpoint_url": store.endpoint_url,
        }
    return {
        "backend": "local",
        "root": str(getattr(store, "root", LOCAL_ROOT)),
    }

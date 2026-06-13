# Phase H-3a — Artifact storage migration runbook

Greenlight artifact storage now flows through an `ArtifactStore`
abstraction with two backends:

| Backend       | When it's selected                                   | Reads / Writes                                                                |
|---------------|------------------------------------------------------|-------------------------------------------------------------------------------|
| `LocalDisk`   | `S3_BUCKET` env var is **unset** (default)           | `/app/backend/storage/screenshots/<eid>/[<engine>/]<cid>/<file>`              |
| `S3`          | `S3_BUCKET` + access keys set (any S3-API backend)   | `s3://<bucket>/executions/<eid>/[<engine>/]<cid>/<file>` w/ 15-min signed URLs |

Same key shape as today's filesystem layout — `screenshots/step_NN.png`,
`video.webm`, `trace.zip` — just prefixed with `executions/`.

## What changes for users

- **Zero regression by default**: no env vars → behaviour is exactly
  identical to pre-H-3a (LocalDiskStore writes to and reads from the
  same paths Playwright already wrote to).
- **With S3 configured**: the trace-viewer iframe + screenshot
  endpoints serve a 302 redirect to a 15-min presigned URL. The
  Playwright runner still writes locally first (it needs a real
  filesystem path); a post-run hook uploads to S3.
- **Audit / migration manifest**: re-runs of the migration script
  skip already-uploaded files via the manifest at
  `/app/backend/storage/_migration_manifest.json`.

## Required environment variables

| Var                  | Required | Notes                                                              |
|----------------------|----------|--------------------------------------------------------------------|
| `S3_BUCKET`          | yes      | Triggers the S3 backend when present.                              |
| `S3_REGION`          | optional | Defaults to `us-east-1`.                                           |
| `S3_ACCESS_KEY`      | yes      | Also reads `AWS_ACCESS_KEY_ID` as a fallback.                      |
| `S3_SECRET_KEY`      | yes      | Also reads `AWS_SECRET_ACCESS_KEY` as a fallback.                  |
| `S3_ENDPOINT_URL`    | optional | Set for non-AWS: MinIO (`http://minio:9000`), R2, B2, GCS XML API. |

## Step-by-step migration

```bash
# 1. Verify env vars are set in the running pod
curl -s $BACKEND/api/storage/info -H "Authorization: Bearer $ADMIN_JWT" | jq
# Expect: {"backend":"s3","bucket":"...","region":"...","endpoint_url":"..."}

# 2. Smoke-test the round-trip
curl -s -X POST $BACKEND/api/storage/test-write -H "Authorization: Bearer $ADMIN_JWT" | jq
# Expect: {"ok":true,"backend":"s3"}

# 3. Dry-run the migration to inventory what would be uploaded
cd /app/backend && python scripts/migrate_artifacts_to_s3.py --dry-run

# 4. Run the migration for real
cd /app/backend && python scripts/migrate_artifacts_to_s3.py

# 5. Verify a previously-local trace now serves from S3 (302 with
#    Location header pointing at *.amazonaws.com / your MinIO host).
curl -s -I "$BACKEND/api/case-runs/<run_id>/trace?token=<jwt>" | head -20
```

## Rollback

The migration is **non-destructive**. Local-disk artifacts stay on
disk after upload. To roll back:
1. Unset `S3_BUCKET` in the pod environment.
2. Restart the backend.
3. The store factory returns `LocalDiskStore` again and reads/writes
   to disk exactly as before H-3a.

The manifest file is safe to keep — it's only consulted on subsequent
migration runs.

## Tested combinations

| Backend                       | Verified by                                                   |
|-------------------------------|---------------------------------------------------------------|
| LocalDisk (default)           | Phase H-2 test suite (5/5 trace-viewer tests still pass)      |
| S3 via mocked aioboto3 client | `tests/test_iter46_phaseH3a_s3.py` (10 tests)                 |
| Real MinIO container          | Not yet validated by paste-evidence — see acceptance #6 below |
| AWS S3                        | Not yet validated by paste-evidence                           |
| Cloudflare R2                 | Not yet validated by paste-evidence                           |

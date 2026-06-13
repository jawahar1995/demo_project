"""Graduate Bucket-A quarantine entries whose tests already use auth fixtures.

Removes map entries where the target test function (or class setup) already
accepts ``admin_client``, ``user_client``, ``auth_client``, or an ``http``
fixture backed by ``admin_client``.

Usage (from repo root):
    python backend/tests/_graduate_bucket_a.py --dry-run
    python backend/tests/_graduate_bucket_a.py
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAP_PATH = ROOT / "_quarantine_map.json"


def _file_has_auth_http(src: str) -> bool:
    return bool(re.search(r"def\s+http\s*\(\s*admin_client", src))


def _file_has_auth_session(src: str) -> bool:
    return bool(re.search(r"def\s+session\s*\(\s*admin_client", src))


def _file_has_auth_s(src: str) -> bool:
    return bool(re.search(r"def\s+s\s*\(\s*admin_client", src))


def _fn_params(src: str, class_name: str | None, func_name: str) -> str | None:
    if class_name:
        m = re.search(
            rf"class\s+{re.escape(class_name)}\b.*?(?=^class\s|\Z)",
            src,
            re.S | re.M,
        )
        block = m.group(0) if m else src
    else:
        block = src
    m = re.search(rf"def\s+{re.escape(func_name)}\s*\(([^)]*)\)", block)
    return m.group(1) if m else None


def _is_auth_migrated(
    params: str | None,
    file_has_auth_http: bool,
    file_has_auth_session: bool,
    file_has_auth_s: bool,
) -> bool:
    if not params:
        return False
    if any(x in params for x in ("admin_client", "user_client", "auth_client")):
        return True
    if file_has_auth_http and re.search(r"\bhttp\b", params):
        return True
    if file_has_auth_session and re.search(r"\bsession\b", params):
        return True
    if file_has_auth_s and re.search(r"\bs\b", params):
        return True
    return False


def _parse_nodeid(nodeid: str) -> tuple[str, str | None, str]:
    parts = nodeid.split("::")
    rel = parts[0]
    if len(parts) == 3:
        return rel, parts[1], parts[2]
    return rel, None, parts[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    qmap: dict = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    bucket_a = {k: v for k, v in qmap.items() if v.get("category") == "bucketA"}
    remove: list[str] = []
    keep: list[str] = []

    for nodeid in bucket_a:
        rel, cls, func = _parse_nodeid(nodeid)
        path = ROOT / rel.replace("tests/", "", 1) if rel.startswith("tests/") else ROOT / rel
        if not path.exists():
            path = ROOT / Path(rel).name
        if not path.exists():
            keep.append(nodeid)
            continue
        src = path.read_text(encoding="utf-8", errors="replace")
        auth_http = _file_has_auth_http(src)
        auth_session = _file_has_auth_session(src)
        auth_s = _file_has_auth_s(src)
        params = _fn_params(src, cls, func)
        if _is_auth_migrated(params, auth_http, auth_session, auth_s):
            remove.append(nodeid)
        else:
            keep.append(nodeid)

    print(f"bucketA total: {len(bucket_a)}")
    print(f"graduate (remove from map): {len(remove)}")
    print(f"still bucketA: {len(keep)}")

    if not args.dry_run and remove:
        for nid in remove:
            qmap.pop(nid, None)
        MAP_PATH.write_text(json.dumps(qmap, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {MAP_PATH} ({len(qmap)} entries remaining)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""Project-level dataset library.

Each dataset is a named, ordered list of variable rows that any case in
the project can opt into (`case.dataset_refs: ["valid_users"]`). When a
case references a dataset, the runner expands it into one runtime case
per row, exactly the same way today's inline `case.datasets` mechanism
already works.

Schema (per entry on `project.datasets`):

    {
      "name":        "valid_users",      # snake_case identifier
      "description": "Users that should always be able to sign in",
      "secret":      false,              # entire dataset is sensitive?
      "rows": [
         {"email": "qa+a@…", "password": "…"},
         {"email": "qa+b@…", "password": "…"},
      ],
      "source":  "user" | "ai" | "import",
      "format":  "table",                # forward-compat: 'generator', 'faker'
    }

CSV / XLSX import:
  POST /projects/{id}/datasets/import (multipart) with a file. The file
  is parsed with the existing openpyxl + csv stdlib helpers; column
  headers become variable names; each row becomes a dataset row.

Secrets: when `secret=True` we encrypt every row value at rest using
the existing crypto_service. The runner decrypts on the way to a step
exactly like project.env_vars secret values.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple


_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def _normalise_dataset_name(name: str) -> Optional[str]:
    n = (name or "").strip().lower()
    n = re.sub(r"\s+", "_", n)
    n = re.sub(r"[^a-z0-9_]+", "", n)
    if not _NAME_RE.match(n):
        return None
    return n


def shape_dataset(in_d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Validate + canonicalise one dataset entry from the API.
    Returns None for invalid payloads."""
    name = _normalise_dataset_name(in_d.get("name") or "")
    if not name:
        return None
    rows_raw = in_d.get("rows") or []
    if not isinstance(rows_raw, list):
        return None
    rows: List[Dict[str, Any]] = []
    for r in rows_raw[:1000]:  # hard cap to avoid runaway growth
        if not isinstance(r, dict):
            continue
        clean: Dict[str, Any] = {}
        for k, v in r.items():
            if not isinstance(k, str):
                continue
            kk = k.strip()
            if not kk:
                continue
            clean[kk] = "" if v is None else str(v)
        if clean:
            rows.append(clean)
    return {
        "name": name,
        "description": str(in_d.get("description") or "")[:240],
        "secret": bool(in_d.get("secret")),
        "rows": rows,
        "source": in_d.get("source") if in_d.get("source") in (
            "user", "ai", "import"
        ) else "user",
        "format": "table",
    }


def mask_dataset(d: Dict[str, Any]) -> Dict[str, Any]:
    """Read-side masking for secret datasets — replaces row values with
    a fixed mask so the UI knows something is set without leaking."""
    out = dict(d)
    if d.get("secret"):
        masked_rows = []
        for r in d.get("rows", []):
            masked_rows.append({k: ("•••" if v else "") for k, v in r.items()})
        out["rows"] = masked_rows
        out["row_count"] = len(d.get("rows", []))
    else:
        out["row_count"] = len(d.get("rows", []))
    return out


# ---- imports ---------------------------------------------------------


def parse_csv(content: bytes) -> Tuple[List[Dict[str, str]], List[str]]:
    """Parse a CSV body into rows + a list of header names. Tolerant
    of UTF-8 BOM (Excel-saved CSVs)."""
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip() for h in (reader.fieldnames or [])]
    rows = []
    for row in reader:
        rows.append({
            (k or "").strip(): ("" if v is None else str(v)).strip()
            for k, v in row.items()
            if k
        })
    return rows, headers


def parse_xlsx(content: bytes) -> Tuple[List[Dict[str, str]], List[str]]:
    """Parse the first sheet of an XLSX file into rows + headers.
    Header row is the first non-empty row."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    headers: List[str] = []
    for row in rows_iter:
        if any(c not in (None, "") for c in row):
            headers = [str(c).strip() if c is not None else "" for c in row]
            break
    rows: List[Dict[str, str]] = []
    for row in rows_iter:
        if not row or all(c in (None, "") for c in row):
            continue
        rows.append({
            (h or f"col_{i}"): ("" if v is None else str(v)).strip()
            for i, (h, v) in enumerate(zip(headers, row))
            if h
        })
    return rows, [h for h in headers if h]


def detect_and_parse(filename: str, content: bytes) -> Tuple[List[Dict[str, str]], List[str]]:
    fn = (filename or "").lower()
    if fn.endswith((".xlsx", ".xls", ".xlsm")):
        return parse_xlsx(content)
    return parse_csv(content)


__all__ = [
    "shape_dataset",
    "mask_dataset",
    "parse_csv",
    "parse_xlsx",
    "detect_and_parse",
]

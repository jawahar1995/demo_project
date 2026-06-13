"""Wave 1 — quarantine burn-down guardrails (unit lane)."""
import json
from pathlib import Path

import pytest

_QMAP = Path(__file__).resolve().parent / "_quarantine_map.json"


@pytest.mark.unit
def test_quarantine_map_within_wave1_targets():
    data = json.loads(_QMAP.read_text(encoding="utf-8"))
    bucket_a = sum(1 for v in data.values() if v.get("category") == "bucketA")
    assert len(data) <= 120, f"total quarantine {len(data)} > 120"
    assert bucket_a <= 50, f"bucketA residue {bucket_a} > 50"
    assert bucket_a < 172, "bucketA count did not decrease from Wave 0 baseline"
"""Prevent silent loss of previously discovered Windows regression tests."""
import json
from pathlib import Path

BASELINE = Path(__file__).with_name("ci_test_inventory.json")


def require_baseline(ids, baseline=None):
    """Allow additions; require explicit review for removal or rename."""
    expected = json.loads(BASELINE.read_text(encoding="utf-8")) if baseline is None else baseline
    if (not isinstance(expected, list) or not expected
            or any(not isinstance(item, str) or not item for item in expected)
            or expected != sorted(set(expected))):
        raise ValueError("invalid CI test inventory baseline")
    missing = sorted(set(expected) - set(ids))
    if missing:
        raise ValueError(f"CI baseline lost {len(missing)} tests: {missing[:20]}")

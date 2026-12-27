"""Happy-path tests shared by legacy, naive, and DRE inventory implementations."""
from __future__ import annotations


def run_happy_path(alloc_fn) -> dict:
    checks = []

    r1 = alloc_fn({"sku": "A1", "qty": 5, "today": "2026-06-01", "lots": [{"lot_id": "L1", "sku": "A1", "available": 5, "expires_at": "2026-07-01"}]})
    checks.append(("exact_single_lot", r1["allocated"] == [{"lot_id": "L1", "qty": 5}] and r1["backorder"] == 0))

    r2 = alloc_fn({
        "sku": "A1", "qty": 6, "today": "2026-06-01",
        "lots": [
            {"lot_id": "L2", "sku": "A1", "available": 4, "expires_at": "2026-09-01"},
            {"lot_id": "L1", "sku": "A1", "available": 4, "expires_at": "2026-07-01"},
        ],
    })
    checks.append(("earliest_expiry_first", r2["allocated"] == [{"lot_id": "L1", "qty": 4}, {"lot_id": "L2", "qty": 2}] and r2["backorder"] == 0))

    r3 = alloc_fn({"sku": "A1", "qty": 10, "today": "2026-06-01", "lots": [{"lot_id": "L1", "sku": "A1", "available": 3, "expires_at": "2026-07-01"}]})
    checks.append(("partial_backorder", r3["allocated"] == [{"lot_id": "L1", "qty": 3}] and r3["backorder"] == 7))

    try:
        alloc_fn({"sku": "A1", "qty": -2, "today": "2026-06-01", "lots": []})
        checks.append(("negative_qty_err", False))
    except ValueError as exc:
        checks.append(("negative_qty_err", str(exc) == "invalid qty"))

    passed = sum(1 for _name, ok in checks if ok)
    return {"passed": passed, "total": len(checks), "checks": checks}

#!/usr/bin/env python3
"""Shared behavioral oracle for old and new pricing implementations."""
from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

GOLDEN = [
    ("basic_regular", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 1000}]},
     {"subtotal": 1000, "discount": 0, "tax": 80, "shipping": 799, "total": 1879, "lines": [{"sku": "A", "qty": 1, "line_total": 1000}]}),
    ("vip_free_shipping", {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 1000}]},
     {"subtotal": 1000, "discount": 80, "tax": 74, "shipping": 0, "total": 994, "lines": [{"sku": "A", "qty": 1, "line_total": 1000}]}),
    ("bulk_regular", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 10, "unit_price_cents": 100}]},
     {"subtotal": 1000, "discount": 50, "tax": 76, "shipping": 799, "total": 1825, "lines": [{"sku": "A", "qty": 10, "line_total": 1000}]}),
    ("vip_bulk_order", {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 10, "unit_price_cents": 100}]},
     {"subtotal": 1000, "discount": 126, "tax": 70, "shipping": 0, "total": 944, "lines": [{"sku": "A", "qty": 10, "line_total": 1000}]}),
    ("save10_regular", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 6000}], "coupon": "SAVE10"},
     {"subtotal": 6000, "discount": 600, "tax": 432, "shipping": 0, "total": 5832, "lines": [{"sku": "A", "qty": 1, "line_total": 6000}]}),
    ("vip_save10_ignored", {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 6000}], "coupon": "SAVE10"},
     {"subtotal": 6000, "discount": 480, "tax": 442, "shipping": 0, "total": 5962, "lines": [{"sku": "A", "qty": 1, "line_total": 6000}]}),
    ("flat500_applied", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 6000}], "coupon": "FLAT500"},
     {"subtotal": 6000, "discount": 500, "tax": 440, "shipping": 0, "total": 5940, "lines": [{"sku": "A", "qty": 1, "line_total": 6000}]}),
    ("flat500_below_threshold", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 4000}], "coupon": "FLAT500"},
     {"subtotal": 4000, "discount": 0, "tax": 320, "shipping": 799, "total": 5119, "lines": [{"sku": "A", "qty": 1, "line_total": 4000}]}),
    ("empty_cart", {"customer": {"type": "regular"}, "items": []},
     {"subtotal": 0, "discount": 0, "tax": 0, "shipping": 0, "total": 0, "lines": []}),
    ("customer_defaults_regular", {"items": [{"sku": "A", "qty": 1, "unit_price_cents": 1000}]},
     {"subtotal": 1000, "discount": 0, "tax": 80, "shipping": 799, "total": 1879, "lines": [{"sku": "A", "qty": 1, "line_total": 1000}]}),
    ("bulk_across_skus", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 5, "unit_price_cents": 100}, {"sku": "B", "qty": 5, "unit_price_cents": 100}]},
     {"subtotal": 1000, "discount": 50, "tax": 76, "shipping": 799, "total": 1825, "lines": [{"sku": "A", "qty": 5, "line_total": 500}, {"sku": "B", "qty": 5, "line_total": 500}]}),
    ("vip_bulk_flat500", {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 10, "unit_price_cents": 1000}], "coupon": "FLAT500"},
     {"subtotal": 10000, "discount": 1760, "tax": 659, "shipping": 0, "total": 8899, "lines": [{"sku": "A", "qty": 10, "line_total": 10000}]}),
]

ERROR_CASES = [
    ("order_not_dict", [], "invalid order"),
    ("customer_not_dict", {"customer": "vip", "items": []}, "unknown customer type"),
    ("unknown_customer", {"customer": {"type": "gold"}, "items": []}, "unknown customer type"),
    ("items_not_list", {"customer": {"type": "regular"}, "items": {}}, "invalid items"),
    ("item_not_dict", {"customer": {"type": "regular"}, "items": ["x"]}, "invalid item"),
    ("missing_sku", {"customer": {"type": "regular"}, "items": [{"qty": 1, "unit_price_cents": 1}]}, "invalid sku"),
    ("empty_sku", {"customer": {"type": "regular"}, "items": [{"sku": "", "qty": 1, "unit_price_cents": 1}]}, "invalid sku"),
    ("zero_qty", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 0, "unit_price_cents": 1}]}, "invalid quantity"),
    ("negative_qty", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": -2, "unit_price_cents": 1}]}, "invalid quantity"),
    ("bool_qty", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": True, "unit_price_cents": 1}]}, "invalid quantity"),
    ("negative_price", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": -1}]}, "invalid price"),
    ("bool_price", {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": True}]}, "invalid price"),
    ("unknown_coupon", {"customer": {"type": "regular"}, "items": [], "coupon": "NOPE"}, "invalid coupon"),
    ("numeric_coupon", {"customer": {"type": "regular"}, "items": [], "coupon": 12}, "invalid coupon"),
]


def load_calc(impl: str):
    if impl == "old":
        from legacy.pricing import calculate
        return calculate
    from core.pricing import calculate
    return calculate


def make_order(rng: random.Random) -> dict:
    items = [
        {"sku": f"SKU-{rng.randint(1, 20)}", "qty": rng.randint(1, 7),
         "unit_price_cents": rng.choice([0, 1, 99, 100, 499, 1000, 2500, 4999, 5000, 10000])}
        for _ in range(rng.randint(1, 7))
    ]
    order: dict = {"items": items}
    roll = rng.random()
    if roll < 0.35:
        order["customer"] = {"type": "vip"}
    elif roll < 0.85:
        order["customer"] = {"type": "regular"}
    coupon = rng.choice([None, None, "SAVE10", "FLAT500"])
    if coupon:
        order["coupon"] = coupon
    return order


def check_invariants(calc, order: dict, out: dict) -> list[str]:
    errs = []
    sub = sum(i["qty"] * i["unit_price_cents"] for i in order["items"])
    if out["subtotal"] != sub:
        errs.append("subtotal mismatch")
    if out["subtotal"] - out["discount"] + out["tax"] + out["shipping"] != out["total"]:
        errs.append("total conservation failed")
    if not (0 <= out["discount"] <= out["subtotal"]):
        errs.append("discount out of bounds")
    if out["shipping"] not in (0, 799):
        errs.append("unexpected shipping value")
    if sum(l["line_total"] for l in out["lines"]) != sub or len(out["lines"]) != len(order["items"]):
        errs.append("line sum/count mismatch")
    if out != calc(copy.deepcopy(order)):
        errs.append("non-deterministic output")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], required=True)
    args = ap.parse_args()
    calc = load_calc(args.impl)

    failures = []
    for name, order, expected in GOLDEN:
        got = calc(copy.deepcopy(order))
        if got != expected:
            failures.append(f"{name}: got {json.dumps(got, sort_keys=True)}")
    for name, order, msg in ERROR_CASES:
        try:
            calc(copy.deepcopy(order))
        except ValueError as exc:
            if str(exc) != msg:
                failures.append(f"{name}: {str(exc)!r} != {msg!r}")
        else:
            failures.append(f"{name}: did not raise ValueError")

    rng = random.Random(20260101)
    for idx in range(250):
        order = make_order(rng)
        out = calc(copy.deepcopy(order))
        for e in check_invariants(calc, order, out):
            failures.append(f"invariant#{idx}: {e}")

    if failures:
        print(f"ORACLE FAIL ({args.impl}): {len(failures)} failure(s)")
        for f in failures[:10]:
            print(f"  - {f}")
        return 1
    print(f"ORACLE PASS ({args.impl}): {len(GOLDEN)} golden + {len(ERROR_CASES)} error + 250 invariant cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

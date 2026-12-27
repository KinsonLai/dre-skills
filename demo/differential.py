#!/usr/bin/env python3
"""Differential oracle: identical inputs through legacy and reconstructed core."""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.pricing import calculate as new_calc  # noqa: E402
from legacy.pricing import calculate as old_calc  # noqa: E402


def call(fn, order):
    try:
        return ("ok", fn(copy.deepcopy(order)))
    except Exception as exc:  # noqa: BLE001
        return ("error", type(exc).__name__, str(exc))


def make_order(rng: random.Random) -> dict:
    items = [
        {"sku": f"SKU-{rng.randint(1, 30)}", "qty": rng.randint(1, 8),
         "unit_price_cents": rng.choice([0, 1, 2, 99, 100, 500, 1000, 2500, 4999, 5000, 5001, 10000])}
        for _ in range(rng.randint(0, 8))
    ]
    order: dict = {"items": items}
    cust = rng.choice(["regular", "vip", None, "gold"])
    if cust is not None:
        order["customer"] = {"type": cust}
    coupon = rng.choice([None, None, "", "SAVE10", "FLAT500", "UNKNOWN"])
    if coupon is not None:
        order["coupon"] = coupon
    return order


def main() -> int:
    rng = random.Random(20260102)
    cases = [make_order(rng) for _ in range(600)] + [
        {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 10, "unit_price_cents": 1000}], "coupon": "FLAT500"},
        {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 5, "unit_price_cents": 100}, {"sku": "B", "qty": 5, "unit_price_cents": 100}]},
        {"customer": {"type": "vip"}, "items": [], "coupon": "SAVE10"},
        {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 4999}], "coupon": "FLAT500"},
        {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 5000}], "coupon": "SAVE10"},
    ]
    diffs = []
    for i, order in enumerate(cases):
        a, b = call(old_calc, order), call(new_calc, order)
        if a != b:
            diffs.append((i, order, a, b))
    if diffs:
        print(f"DIFFERENTIAL FAIL: {len(diffs)}/{len(cases)} mismatches")
        for i, order, a, b in diffs[:5]:
            print(f"  case {i}: {json.dumps(order, sort_keys=True)} old={a} new={b}")
        return 1
    print(f"DIFFERENTIAL PASS: {len(cases)} cases matched exactly (outputs and errors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

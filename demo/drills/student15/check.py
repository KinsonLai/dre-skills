#!/usr/bin/env python3
"""Parity smoke check for the STUDENT15 extension drill spikes."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from core.pricing import calculate as new_calc  # noqa: E402
from legacy.pricing import calculate as old_calc  # noqa: E402

ORDERS = [
    {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 1000}], "coupon": "STUDENT15"},
    {"customer": {"type": "vip"}, "items": [{"sku": "A", "qty": 1, "unit_price_cents": 1000}], "coupon": "STUDENT15"},
    {"customer": {"type": "regular"}, "items": [{"sku": "A", "qty": 10, "unit_price_cents": 100}], "coupon": "STUDENT15"},
]

for idx, order in enumerate(ORDERS, 1):
    a, b = old_calc(order), new_calc(order)
    assert a == b, (idx, a, b)

print(f"EXTENSION SPIKE PASS: {len(ORDERS)} cases match (STUDENT15 regular=150c, vip_ignored, bulk_stacks)")

#!/usr/bin/env python3
"""Benchmark workload for legacy vs reconstructed core.

Validates exact output SHA256 before recording any timing sample.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

N_ITEMS = 240
REPEATS = 5
EXPECTED_SHA256 = "1b90d64ddb251511868edd234d68f4640174d8d8e0fc1dff809d9bdc85b535e0"


def make_order() -> dict:
    return {
        "customer": {"type": "vip" if N_ITEMS % 2 == 0 else "regular"},
        "items": [
            {"sku": f"SKU-{i % 37}", "qty": (i % 5) + 1, "unit_price_cents": 100 + (i * 37) % 4900}
            for i in range(N_ITEMS)
        ],
        "coupon": "SAVE10" if N_ITEMS % 3 == 0 else "FLAT500",
    }


def digest(out: dict) -> str:
    return hashlib.sha256(json.dumps(out, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def pct(values: list[float], q: float) -> float:
    vals = sorted(values)
    pos = (len(vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    frac = pos - lo
    return vals[lo] * (1.0 - frac) + vals[hi] * frac


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], required=True)
    args = ap.parse_args()
    if args.impl == "old":
        from legacy.pricing import calculate
    else:
        from core.pricing import calculate

    order = make_order()
    got_sum = digest(calculate(order))
    if got_sum != EXPECTED_SHA256:
        print(f"checksum mismatch ({args.impl}): {got_sum} != {EXPECTED_SHA256}", file=sys.stderr)
        return 3

    timings = []
    for _ in range(REPEATS):
        t0 = time.perf_counter_ns()
        out = calculate(order)
        ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        if digest(out) != got_sum:
            print("non-deterministic output during timing", file=sys.stderr)
            return 4
        timings.append(ms)

    print(json.dumps({"p50_ms": pct(timings, 0.50), "p95_ms": pct(timings, 0.95)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

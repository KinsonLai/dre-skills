#!/usr/bin/env python3
"""Benchmark workload for booking ledger (legacy dicts vs reconstructed dataclasses).

Validates exact SHA256 digest of the preserved workload output before recording timings.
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

from oracle import _make_adapter  # noqa: E402

N_SLOTS = 40
REPEATS = 15


def make_fixture() -> dict:
    return {
        "slots": {
            f"S{i:02d}": {"id": f"S{i:02d}", "day": i % 20, "price_cents": 5000 + i * 100, "fee_cents": 400, "booked_by": None}
            for i in range(N_SLOTS)
        },
        "credits": {"u1": 10_000_000},
        "coupons": {"SAVE10": {"percent": 10, "limit": 5}},
        "waivers": [{"day": 3, "amount_cents": 200, "active": True}],
    }


def run_once(adapter_cls) -> dict:
    a = adapter_cls(make_fixture())
    created = []
    for i in range(N_SLOTS):
        b = a.create("u1", f"S{i:02d}", now_day=0, coupon_code="SAVE10" if i % 8 == 0 else None)
        created.append(b["id"])
    for bid in created[:10]:
        a.cancel(bid)
    page = a.list_bookings(page=1, page_size=20)
    return {"credits_left": a.credits("u1"), "total": page["total"], "first_ids": [x["id"] for x in page["items"][:5]]}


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
    adapter_cls = _make_adapter(args.impl)

    expected = digest(run_once(_make_adapter("old")))
    got = digest(run_once(adapter_cls))
    if got != expected:
        print(f"checksum mismatch ({args.impl}): {got} != {expected}", file=sys.stderr)
        return 3

    timings = []
    for _ in range(REPEATS):
        t0 = time.perf_counter_ns()
        out = run_once(adapter_cls)
        ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        if digest(out) != expected:
            print("non-deterministic output during timing", file=sys.stderr)
            return 4
        timings.append(ms)

    print(json.dumps({"p50_ms": pct(timings, 0.50), "p95_ms": pct(timings, 0.95)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Starter benchmark: validates smoke checksum BEFORE timing, emits p50_ms JSON."""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], default="old")
    args = ap.parse_args()
    target = oracle.ROOT / (oracle.OLD_REL if args.impl == "old" else oracle.NEW_REL)
    fallback = False
    if args.impl == "new" and not target.exists():
        target = oracle.ROOT / oracle.OLD_REL
        fallback = True
    check = oracle.run_oracle(target)
    checksum = hashlib.sha256(json.dumps(check["exports"], sort_keys=True).encode("utf-8")).hexdigest()[:12]
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        oracle.run_oracle(target)
        samples.append((time.perf_counter() - t0) * 1000.0)
    print(json.dumps({"p50_ms": round(statistics.median(samples), 4), "checksum": checksum, "fallback_to_old": fallback, "mode": check["mode"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Benchmark startup + scan + firewall CLI invocation cost (before monolith vs modular dre_cli)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
BEFORE_CLI = CS_ROOT / "before" / "dre.py"
AFTER_CLI = (CS_ROOT / "after_cli" / "dre.py") if (CS_ROOT / "after_cli" / "dre.py").is_file() else (REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py")


def _run_scan(cli_path: Path, target: Path) -> str:
    cp = subprocess.run([sys.executable, str(cli_path), "scan", str(target), "--json"], cwd=str(target), shell=False, text=True, capture_output=True, timeout=60)
    if cp.returncode != 0:
        raise RuntimeError(f"scan failed: {cp.stderr}")
    return cp.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["before", "after"], required=True)
    ap.add_argument("--repeats", type=int, default=int(os.environ.get("DRE_BENCH_REPEATS", "5")))
    args = ap.parse_args()
    cli_path = BEFORE_CLI if args.impl == "before" else AFTER_CLI
    with tempfile.TemporaryDirectory(prefix="dre-cli-bench-") as td:
        target = Path(td)
        (target / "mod.py").write_text("# TODO: verify edge\ndef f(x):\n    return x * 2\n", encoding="utf-8")
        # Correctness checksum BEFORE timing.
        first = json.loads(_run_scan(cli_path, target))
        assert first["files_scanned"] == 1 and first["marker_count"] == 1
        checksum = hashlib.sha256(json.dumps({"files": first["files_scanned"], "markers": first["marker_count"]}, sort_keys=True).encode()).hexdigest()[:12]
        samples = []
        for _ in range(max(1, args.repeats)):
            t0 = time.perf_counter()
            _run_scan(cli_path, target)
            samples.append((time.perf_counter() - t0) * 1000.0)
    print(json.dumps({"p50_ms": round(statistics.median(samples), 3), "checksum": checksum}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

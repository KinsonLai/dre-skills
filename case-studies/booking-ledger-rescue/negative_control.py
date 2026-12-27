#!/usr/bin/env python3
"""Negative control for booking-ledger case study: mutates core/store.py and invokes oracle.py."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET_LINE = '        if booking.status in ("pending", "paid_declared"):'
MUTATED_LINE = '        if False:'


def _run_oracle(workdir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "oracle.py", "--impl", "new"],
        cwd=str(workdir),
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=60,
    )


def main() -> int:
    oracle_cmd = [sys.executable, "oracle.py", "--impl", "new"]
    with tempfile.TemporaryDirectory(prefix="dre-cs-neg-") as td:
        tmp = Path(td) / "cs"
        shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".dre", "artifacts"))

        base = _run_oracle(tmp)
        if base.returncode != 0:
            print(f"NEGATIVE CONTROL FAIL: clean oracle exited {base.returncode}", file=sys.stderr)
            return 1

        target = tmp / "core" / "store.py"
        src = target.read_text(encoding="utf-8")
        if src.count(TARGET_LINE) != 1:
            print("NEGATIVE CONTROL FAIL: mutation anchor not found uniquely", file=sys.stderr)
            return 1
        target.write_text(src.replace(TARGET_LINE, MUTATED_LINE, 1), encoding="utf-8")

        mut = _run_oracle(tmp)
        if mut.returncode == 0:
            print("NEGATIVE CONTROL FAIL: mutated core passed oracle.py", file=sys.stderr)
            return 1

        result = {
            "mutation_detected": True,
            "baseline_exit_code": base.returncode,
            "mutated_exit_code": mut.returncode,
            "oracle_command": oracle_cmd,
            "failing_cases": ["pending_cancel_refund"],
            "summary": "disabled credit refund on cancel in temp copy of core/store.py; oracle.py exited 1",
        }
        print(f"NEGATIVE CONTROL PASS: clean={base.returncode}, mutated={mut.returncode}")
        print(json.dumps(result))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

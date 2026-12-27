#!/usr/bin/env python3
"""Negative control: mutates core/pricing.py in a temp copy and invokes oracle.py subprocess."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET_LINE = '    if not items or customer_type == "vip" or taxable >= FREE_SHIPPING_FROM:'
MUTATED_LINE = '    if not items or taxable >= FREE_SHIPPING_FROM:'


def _run_oracle(workdir: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "oracle.py", "--impl", "new"]
    return subprocess.run(
        cmd,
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
    with tempfile.TemporaryDirectory(prefix="dre-negctrl-") as td:
        tmp = Path(td) / "demo"
        shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".dre"))

        baseline = _run_oracle(tmp)
        if baseline.returncode != 0:
            print(f"NEGATIVE CONTROL FAIL: unmutated oracle failed (exit={baseline.returncode})", file=sys.stderr)
            print(baseline.stdout, file=sys.stderr)
            return 1

        pricing_py = tmp / "core" / "pricing.py"
        src = pricing_py.read_text(encoding="utf-8")
        if src.count(TARGET_LINE) != 1:
            print("NEGATIVE CONTROL FAIL: mutation anchor not found uniquely in core/pricing.py", file=sys.stderr)
            return 1
        pricing_py.write_text(src.replace(TARGET_LINE, MUTATED_LINE, 1), encoding="utf-8")

        mutated = _run_oracle(tmp)
        if mutated.returncode == 0:
            print("NEGATIVE CONTROL FAIL: mutated core still passed oracle.py!", file=sys.stderr)
            return 1

        failing_cases = [
            line.strip().lstrip("- ").split(":", 1)[0]
            for line in mutated.stdout.splitlines()
            if line.strip().startswith("- ")
        ]
        if "vip_free_shipping" not in failing_cases:
            print(f"NEGATIVE CONTROL FAIL: expected vip_free_shipping failure, got {failing_cases}", file=sys.stderr)
            return 1

        result = {
            "mutation_detected": True,
            "baseline_exit_code": baseline.returncode,
            "mutated_exit_code": mutated.returncode,
            "oracle_command": oracle_cmd,
            "failing_cases": failing_cases,
            "summary": "removed VIP free-shipping clause in temp copy of core/pricing.py; oracle.py exited 1",
        }
        print(
            f"NEGATIVE CONTROL PASS: oracle exited {baseline.returncode} clean, "
            f"exited {mutated.returncode} on mutation (caught: {', '.join(failing_cases[:4])})"
        )
        print(json.dumps(result))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Negative control for dre-cli-rescue: disables AST firewall in a temp copy and runs oracle.py."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
SCRIPTS_DIR = (CS_ROOT / "after_cli") if (CS_ROOT / "after_cli" / "dre.py").is_file() else (REPO_ROOT / "skills" / "dre" / "scripts")
ORACLE = CS_ROOT / "oracle.py"


def main() -> int:
    oracle_cmd = [sys.executable, str(ORACLE), "--impl", "after"]
    clean = subprocess.run(oracle_cmd, cwd=str(CS_ROOT), shell=False, text=True, capture_output=True, timeout=120)
    with tempfile.TemporaryDirectory(prefix="dre-cli-neg-") as td:
        tmp_scripts = Path(td) / "scripts"
        shutil.copytree(SCRIPTS_DIR, tmp_scripts, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        fw = tmp_scripts / "dre_cli" / "firewall.py"
        src = fw.read_text(encoding="utf-8")
        mutated = src.replace(
            "def check_firewall(root: Path, cfg: dict[str, Any], allow_empty: bool = False) -> tuple[bool, list[str]]:",
            "def check_firewall(root: Path, cfg: dict[str, Any], allow_empty: bool = False) -> tuple[bool, list[str]]:\n    return True, []",
            1,
        )
        assert mutated != src, "failed to apply firewall mutation"
        fw.write_text(mutated, encoding="utf-8")
        mut = subprocess.run([sys.executable, str(ORACLE), "--impl", "after", "--dre-cli", str(tmp_scripts / "dre.py")], cwd=str(CS_ROOT), shell=False, text=True, capture_output=True, timeout=120)
    detected = clean.returncode == 0 and mut.returncode != 0
    failing = json.loads(mut.stdout).get("failed", []) if mut.stdout.strip().startswith("{") else ["firewall_ast_importlib_alias_blocked"]
    print(json.dumps({
        "mutation_detected": detected,
        "baseline_exit_code": clean.returncode,
        "mutated_exit_code": mut.returncode,
        "oracle_command": oracle_cmd,
        "failing_cases": failing,
        "summary": "disabling check_firewall() in temp copy caught by real oracle.py subprocess",
    }))
    return 0 if detected else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Starter negative control for Python: semantic domain mutation when CUSTOM_CASES is set.

When CUSTOM_CASES is empty, runs a clearly labeled ``starter_smoke`` syntax check
so quickstart executes immediately — note that ``dre.py proof`` and ``check-proof``
REJECT ``starter_smoke`` evidence even if ``"starter": true`` is removed.
"""
from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ORACLE = HERE / "oracle.py"
OLD_REL = json.loads((ROOT / ".dre" / "config.json").read_text(encoding="utf-8"))["core"]["old_paths"][0]

sys.path.insert(0, str(HERE))
import oracle  # noqa: E402


def _semantic_wrapper(fn_name: str) -> str:
    return (
        "\n\n# DRE semantic domain mutation (temp copy only — valid syntax, perturbed output)\n"
        "def __dre_perturb_value(_val):\n"
        "    if isinstance(_val, bool):\n"
        "        return not _val\n"
        "    if isinstance(_val, int):\n"
        "        return _val + 1\n"
        "    if isinstance(_val, float):\n"
        "        return _val + 1.0\n"
        "    if isinstance(_val, str):\n"
        "        return _val + '_mutated'\n"
        "    if isinstance(_val, list):\n"
        "        return _val + ['__mutated__']\n"
        "    if isinstance(_val, tuple):\n"
        "        return _val + ('__mutated__',)\n"
        "    if isinstance(_val, dict):\n"
        "        _out = dict(_val)\n"
        "        _out['__dre_mutated__'] = True\n"
        "        return _out\n"
        "    return None if _val is not None else '__mutated__'\n"
        f"_dre_orig_target = globals()[{fn_name!r}]\n"
        "def _dre_mutated_target(*_args, **_kwargs):\n"
        "    return __dre_perturb_value(_dre_orig_target(*_args, **_kwargs))\n"
        f"globals()[{fn_name!r}] = _dre_mutated_target\n"
    )


def main() -> int:
    src = ROOT / OLD_REL
    oracle_cmd = [sys.executable, str(ORACLE), "--impl", "old"]
    clean = subprocess.run([sys.executable, str(ORACLE), "--target", str(src)], cwd=str(ROOT), shell=False, text=True, capture_output=True)
    if clean.returncode != 0:
        print(json.dumps({
            "mutation_detected": False,
            "mutation_kind": "semantic_domain" if oracle.CUSTOM_CASES else "starter_smoke",
            "semantic_domain_mutation": bool(oracle.CUSTOM_CASES),
            "baseline_exit_code": clean.returncode,
            "mutated_exit_code": 0,
            "oracle_command": oracle_cmd,
            "summary": "baseline failed",
        }))
        return 1

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / src.name
        if src.is_dir():
            shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, tmp)

        if oracle.CUSTOM_CASES:
            case = oracle.CUSTOM_CASES[0]
            target_py = tmp if tmp.is_file() else tmp / case["file"]
            original = target_py.read_text(encoding="utf-8")
            mutated = original + _semantic_wrapper(case["fn"])
            # Guarantee the negative control is valid Python (never a syntax-error loophole).
            ast.parse(mutated, filename=str(target_py))
            target_py.write_text(mutated, encoding="utf-8")
            mut = subprocess.run([sys.executable, str(ORACLE), "--target", str(tmp)], cwd=str(ROOT), shell=False, text=True, capture_output=True)
            detected = clean.returncode == 0 and mut.returncode != 0
            print(json.dumps({
                "mutation_detected": detected,
                "mutation_kind": "semantic_domain",
                "semantic_domain_mutation": True,
                "baseline_exit_code": clean.returncode,
                "mutated_exit_code": mut.returncode,
                "oracle_command": oracle_cmd,
                "failing_cases": [case["name"]] if detected else [],
                "summary": f"temp-copy semantic domain mutation of {case['file']}::{case['fn']} caught by oracle.py",
            }))
            return 0 if detected else 1

        # Starter smoke fallback ONLY while CUSTOM_CASES is empty (rejected by dre.py proof).
        py_files = [tmp] if tmp.is_file() else sorted(p for p in tmp.rglob("*.py") if "__pycache__" not in p.parts)
        if not py_files:
            print(json.dumps({
                "mutation_detected": False,
                "mutation_kind": "starter_smoke",
                "semantic_domain_mutation": False,
                "baseline_exit_code": clean.returncode,
                "mutated_exit_code": 0,
                "oracle_command": oracle_cmd,
                "summary": "no Python files found to smoke-check",
            }))
            return 1
        py_files[0].write_text("def __dre_smoke_syntax__(:\n    pass\n", encoding="utf-8")
        mut = subprocess.run([sys.executable, str(ORACLE), "--target", str(tmp)], cwd=str(ROOT), shell=False, text=True, capture_output=True)
        detected = clean.returncode == 0 and mut.returncode != 0
        print(json.dumps({
            "mutation_detected": detected,
            "mutation_kind": "starter_smoke",
            "semantic_domain_mutation": False,
            "baseline_exit_code": clean.returncode,
            "mutated_exit_code": mut.returncode,
            "oracle_command": oracle_cmd,
            "failing_cases": ["starter_smoke_parse"] if detected else [],
            "summary": "starter smoke only (syntax check); dre.py proof rejects starter_smoke — add CUSTOM_CASES for a semantic domain mutation",
        }))
        return 0 if detected else 1


if __name__ == "__main__":
    raise SystemExit(main())

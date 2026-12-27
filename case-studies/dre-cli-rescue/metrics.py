#!/usr/bin/env python3
"""Structure & auditability metrics using identical AST/source rules on before/dre.py vs dre_cli/."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
BEFORE_FILE = CS_ROOT / "before" / "dre.py"
AFTER_DIR = (CS_ROOT / "after_cli") if (CS_ROOT / "after_cli" / "dre.py").is_file() else (REPO_ROOT / "skills" / "dre" / "scripts")


def _max_depth(node: ast.AST, depth: int = 0) -> int:
    bump = 1 if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)) else 0
    cur = depth + bump
    best = cur
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        best = max(best, _max_depth(child, cur))
    return best


def measure(files: list[Path], all_files: list[Path]) -> dict[str, int | float]:
    max_file_lines = 0
    max_fn_lines = 0
    max_nesting = 0
    max_fn_branches = 0
    core_loc = 0
    total_branches = 0

    for f in files:
        text = f.read_text(encoding="utf-8")
        raw_lines = text.splitlines()
        max_file_lines = max(max_file_lines, len(raw_lines))
        core_loc += sum(1 for ln in raw_lines if ln.strip() and not ln.lstrip().startswith("#"))
        tree = ast.parse(text, filename=str(f))
        for n in ast.walk(tree):
            if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp)):
                total_branches += 1
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(n, "end_lineno", n.lineno)
                max_fn_lines = max(max_fn_lines, max(1, end - n.lineno + 1))
                max_nesting = max(max_nesting, _max_depth(n))
                fn_b = sum(1 for sub in ast.walk(n) if isinstance(sub, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp)))
                max_fn_branches = max(max_fn_branches, fn_b)

    total_non_empty = sum(
        sum(1 for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip())
        for f in all_files
    )
    return {
        "file_count": len(files),
        "max_file_lines": max_file_lines,
        "max_function_lines": max_fn_lines,
        "max_nesting": max_nesting,
        "max_function_branches": max_fn_branches,
        "core_loc": core_loc,
        "core_complexity": total_branches,
        "total_non_empty_with_templates": total_non_empty,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["before", "after"], required=True)
    args = ap.parse_args()
    if args.impl == "before":
        files = [BEFORE_FILE]
        all_files = [BEFORE_FILE]
    else:
        py_core = [AFTER_DIR / "dre.py", *sorted((AFTER_DIR / "dre_cli").glob("*.py"))]
        all_files = [*py_core, *sorted((AFTER_DIR / "dre_cli" / "starter_templates").rglob("*"))]
        all_files = [p for p in all_files if p.is_file() and "__pycache__" not in p.parts]
        files = py_core
    print(json.dumps(measure(files, all_files)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

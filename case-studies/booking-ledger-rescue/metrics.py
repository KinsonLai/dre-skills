#!/usr/bin/env python3
"""Identical AST structure metrics for legacy vs reconstructed booking ledger."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def source_files(impl: str) -> list[Path]:
    base = ROOT / ("legacy" if impl == "old" else "core")
    return sorted(base.rglob("*.py"))


def count_loc(files: list[Path]) -> int:
    total = 0
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                total += 1
    return total


def max_function_lines(files: list[Path]) -> int:
    best = 0
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", node.lineno)
                best = max(best, end - node.lineno + 1)
    return best


def count_complexity(files: list[Path]) -> int:
    total = 0
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp)):
                total += 1
            elif isinstance(node, ast.comprehension):
                total += 1 + len(node.ifs)
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], required=True)
    args = ap.parse_args()
    files = source_files(args.impl)
    print(json.dumps({
        "core_loc": count_loc(files),
        "core_complexity": count_complexity(files),
        "max_function_lines": max_function_lines(files),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

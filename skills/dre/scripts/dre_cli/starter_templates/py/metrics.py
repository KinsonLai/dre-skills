#!/usr/bin/env python3
"""Starter structure metrics: identical AST counting on old and new."""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle  # noqa: E402


def measure(target: Path) -> dict:
    files = [target] if target.is_file() else sorted(p for p in target.rglob("*.py") if "__pycache__" not in p.parts)
    loc = cpx = max_fn = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        loc += sum(1 for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
        tree = ast.parse(text, filename=str(f))
        for n in ast.walk(tree):
            if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp)):
                cpx += 1
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                max_fn = max(max_fn, max(1, getattr(n, "end_lineno", n.lineno) - n.lineno + 1))
    return {"core_loc": loc, "core_complexity": cpx, "max_function_lines": max_fn, "file_count": len(files)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], default="old")
    args = ap.parse_args()
    target = oracle.ROOT / (oracle.OLD_REL if args.impl == "old" else oracle.NEW_REL)
    fallback = False
    if args.impl == "new" and not target.exists():
        target = oracle.ROOT / oracle.OLD_REL
        fallback = True
    out = measure(target)
    out["fallback_to_old"] = fallback
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

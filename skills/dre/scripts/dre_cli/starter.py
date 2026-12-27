"""Zero-cliff quickstart: copies runnable lite starter harness (Python or JS/TS) into .dre/starter/."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .common import DRE_DIR, git_info, is_overlap, now_iso, print_teaching_error, write_json
from .scan import _derive_module_names, _suggest_new_path, analyze_target

TEMPLATES_DIR = Path(__file__).resolve().parent / "starter_templates"


def _build_ledger_rows(summary: dict[str, Any], old_rel: str, operator: str) -> list[dict[str, Any]]:
    rows = [
        {
            "id": f"K-{idx:03d}",
            "statement": f"[VERIFY] Review {m['tag']} at {m['source']}: {m['text']}",
            "kind": "contract",
            "risk": "medium",
            "evidence": "E0",
            "sources": [m["source"]],
            "disposition": "pending",
            "status": "open",
            "oracle": [],
            "new_core": [],
            "owner": operator,
        }
        for idx, m in enumerate(summary["markers"][:25], 1)
    ]
    if not rows:
        rows.append({
            "id": "K-001",
            "statement": f"[VERIFY] Document observable public behavior of {old_rel} before replacing code.",
            "kind": "contract",
            "risk": "high",
            "evidence": "E0",
            "sources": [f"code:{old_rel}"],
            "disposition": "pending",
            "status": "open",
            "oracle": [],
            "new_core": [],
            "owner": operator,
        })
    return rows


def _copy_starter_files(starter_dir: Path, is_jsts: bool) -> list[str]:
    src_dir = TEMPLATES_DIR / ("js" if is_jsts else "py")
    starter_dir.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for src in sorted(src_dir.iterdir()):
        if src.is_file():
            shutil.copy2(src, starter_dir / src.name)
            names.append(src.name)
    return names


def _starter_commands(is_jsts: bool, py_exe: str, hint_text: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
    runner = "node" if is_jsts else py_exe
    ext = "mjs" if is_jsts else "py"
    oracle_file = f".dre/starter/oracle.{ext}"
    commands = {
        "baseline_old": {"configured": True, "starter": True, "cmd": [runner, oracle_file, "--impl", "old"], "timeout": 180, "hint": f"Edit CUSTOM_CASES in {oracle_file} (hint: {hint_text})."},
        "baseline_new": {"configured": True, "starter": True, "cmd": [runner, oracle_file, "--impl", "new"], "timeout": 180, "hint": "Runs the SAME oracle against new core once created."},
        "differential": {"configured": True, "starter": True, "cmd": [runner, f".dre/starter/differential.{ext}"], "timeout": 180, "hint": "Self-consistency check until new core exists, then compares old vs new exports & CUSTOM_CASES."},
        "negative_control": {"configured": True, "starter": True, "cmd": [runner, f".dre/starter/negative_control.{ext}"], "timeout": 180, "hint": "Applies semantic domain mutation when CUSTOM_CASES is set (starter_smoke syntax checks are rejected by dre.py proof)."},
    }
    bench_tpl = {
        "configured": True, "starter": True,
        "command": [runner, f".dre/starter/bench.{ext}", "--impl", "{variant}"],
        "variants": {"old": "old", "new": "new"}, "samples": 5, "warmups": 1, "timeout": 120,
        "seed": 42, "resamples": 500, "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1,
        "metrics": {"p50_ms": {"direction": "lower", "primary": True}},
        "note": "Validates export checksum BEFORE timing. Replace starter:true once CUSTOM_CASES exercises real workload.",
    }
    struct_tpl = {
        "configured": True, "starter": True,
        "command": [runner, f".dre/starter/metrics.{ext}", "--impl", "{variant}"],
        "variants": {"old": "old", "new": "new"}, "timeout": 60, "min_improvement": 0.05, "max_regression": 0.05, "min_improved_primary": 2,
        "metrics": {"core_loc": {"direction": "lower", "primary": True}, "core_complexity": {"direction": "lower", "primary": True}},
        "note": "Applies identical counting rules to old and new.",
    }
    return commands, bench_tpl, struct_tpl, oracle_file


def _resolve_quickstart_paths(args: argparse.Namespace) -> tuple[Path, str, str, dict[str, Any]] | None:
    target = Path(args.path).resolve()
    if not target.exists():
        print_teaching_error(f"path does not exist: {target}", "quickstart scans an existing messy file or directory without modifying it.", "verify the path and re-run 'dre.py quickstart <path>'.")
        return None
    summary = analyze_target(target, limit=args.limit)
    if not args.root and target.is_dir() and target == Path(summary["repo_root"]).resolve():
        print_teaching_error(
            "quickstart target is the repo root",
            "scaffolding here would write .dre/ outside the repo and treat the whole repo as the old core.",
            "point quickstart at the messy module inside the repo, e.g. 'dre.py quickstart src/legacy_billing'.",
        )
        return None
    root = Path(args.root).resolve() if args.root else Path(summary["repo_root"]).resolve()
    try:
        old_rel = target.relative_to(root).as_posix()
    except ValueError:
        root = target.parent
        old_rel = target.relative_to(root).as_posix()
    if old_rel in ("", "."):
        if target.parent == target:
            print_teaching_error("cannot scaffold filesystem root", "quickstart needs a module or subdirectory path.", "pass a specific directory or file path.")
            return None
        root, old_rel = target.parent, target.name
    new_rel = args.new_core if args.new_core else _suggest_new_path(root, old_rel)
    overlap = is_overlap(root, [old_rel], [new_rel])
    if overlap:
        print_teaching_error(f"old/new paths overlap: {overlap}", "the reconstructed core must live separately for firewall isolation.", "pass a non-overlapping --new-core path.")
        return None
    return root, old_rel, new_rel, summary


def _write_workspace(root: Path, dre_dir: Path, name: str, args: argparse.Namespace, summary: dict[str, Any], old_rel: str, new_rel: str, is_jsts: bool, py_exe: str, oracle_file: str, cli_path: Path) -> None:
    lang = summary["stack"]["primary_language"]
    forbidden_mods = _derive_module_names(root, [old_rel], [new_rel])
    # Path-form pattern only: a bare old_rel like "legacy" would substring-
    # match innocent docstrings/comments in the new core (false positive).
    forbidden_pats = sorted({f"{old_rel}/", *(f"from {m}" for m in forbidden_mods), *(f"import {m}" for m in forbidden_mods)})
    hint_text = ", ".join(summary["stack"]["test_runner_hints"] or ["<your-test-runner>"])
    commands, bench_tpl, struct_tpl, _ = _starter_commands(is_jsts, py_exe, hint_text)
    ledger_rows = _build_ledger_rows(summary, old_rel, args.operator)
    cfg = {
        "name": name, "tier": args.tier, "mode": args.mode, "created_at": now_iso(),
        "git_branch_at_init": git_info(root)["branch"], "branch_warning": git_info(root)["branch"] in ("main", "master"),
        "stack": summary["stack"],
        "core": {
            "old_paths": [old_rel], "new_paths": [new_rel],
            "allowed_paths": [new_rel] if args.mode != "partial" else [new_rel, old_rel],
            "forbidden_modules": forbidden_mods, "infer_forbidden_modules": True, "forbidden_patterns": forbidden_pats, "allow_dynamic_imports": False,
        },
        "owners": {"operator": args.operator, "builder": args.builder, "verifier": args.verifier},
        "oracle": {"negative_control": "run 'dre.py run negative_control' (starter harness ready)"},
        "rollback": {"strategy": "git revert / restore from sealed archive", "rehearsed": False, "triggers": ["unexpected differential mismatch", "error rate spike", "test suite failure"]},
    }
    (dre_dir / "evidence").mkdir(parents=True, exist_ok=True)
    (dre_dir / "archive").mkdir(parents=True, exist_ok=True)
    _copy_starter_files(dre_dir / "starter", is_jsts)
    write_json(dre_dir / "config.json", cfg)
    write_json(dre_dir / "commands.json", commands)
    write_json(dre_dir / "conformance.json", {"discrepancies_triaged": False, "unexplained_discrepancies": 0})
    write_json(dre_dir / "benchmark.json", bench_tpl)
    write_json(dre_dir / "structure.json", struct_tpl)
    write_json(dre_dir / "extension.json", {"configured": False, "min_drills": 1, "drills": [], "note": "Optional on lite tier; required on standard/strict."})
    write_json(dre_dir / "rollback.json", {"strategy": "git revert / restore from sealed archive", "rehearsed": False, "triggers": ["unexpected differential mismatch"], "revert_steps": ["Switch routing back to archive/old path", "Re-run baseline_old"]})
    (dre_dir / "ledger.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ledger_rows), encoding="utf-8")
    if not (dre_dir / "decisions.jsonl").exists():
        (dre_dir / "decisions.jsonl").write_text("", encoding="utf-8")
    if not (dre_dir / "results.json").exists():
        write_json(dre_dir / "results.json", {})
    ts_note = ""
    if is_jsts:
        counts = summary["stack"].get("language_counts") or {}
        if counts.get("typescript", 0) > 0:
            old_target = root / old_rel
            has_tsx = (
                old_target.suffix.lower() == ".tsx"
                if old_target.is_file()
                else any(p.suffix.lower() == ".tsx" for p in old_target.rglob("*.tsx") if "node_modules" not in p.parts)
            )
            if has_tsx:
                ts_note = "\n## TypeScript / TSX Runner Note\n\nNode.js cannot import `.tsx` JSX directly. Use `npx tsx .dre/starter/oracle.mjs`, `vitest`, or point `CUSTOM_CASES` at compiled `.js`/`.mjs` output.\n"
            else:
                ts_note = "\n## TypeScript Runner Note\n\n`.ts` imports require Node.js 22.18+/24+ native type-stripping, `node --experimental-strip-types` (Node 22.6–22.17), `npx tsx`, `ts-node`, or compiled `.js`/`.mjs` output.\n"
    readme = (
        f"# DRE Workspace: {name}\n\n"
        f"- Mode: `{args.mode}` · Tier: `{args.tier}` · Stack: `{lang}` · Harness: `{'JS/TS (.mjs)' if is_jsts else 'Python (.py)'}`\n"
        f"- Old: `{old_rel}` -> New: `{new_rel}` · Seeded ledger: `{len(ledger_rows)}` open `E0` row(s)\n\n"
        "## Runnable Right Now\n\n"
        f"1. `{py_exe} \"{cli_path}\" run baseline_old --root \"{root}\"`\n"
        f"2. `{py_exe} \"{cli_path}\" run negative_control --root \"{root}\"`\n"
        f"3. `{py_exe} \"{cli_path}\" run differential --root \"{root}\"`\n"
        f"4. `{py_exe} \"{cli_path}\" next --root \"{root}\"`\n\n"
        "## The One Edit That Makes It Yours\n\n"
        f"Add 3-5 real calls & expected outputs to `CUSTOM_CASES` in `{oracle_file}`, then remove `\"starter\": true` from `.dre/commands.json`. `dre.py proof` rejects both `\"starter\": true` and `starter_smoke` syntax-only negative controls until real domain assertions run.\n"
        f"{ts_note}"
    )
    (dre_dir / "README.md").write_text(readme, encoding="utf-8")


def cmd_quickstart(args: argparse.Namespace) -> int:
    resolved = _resolve_quickstart_paths(args)
    if resolved is None:
        return 2
    root, old_rel, new_rel, summary = resolved
    dre_dir = root / DRE_DIR
    if (dre_dir / "config.json").exists() and not args.force and not args.dry_run:
        print_teaching_error(f"{dre_dir / 'config.json'} already exists", "refusing to overwrite an active DRE workspace.", "use --force to regenerate, or run 'dre.py doctor'.")
        return 2
    lang = summary["stack"]["primary_language"]
    is_jsts = lang in ("javascript", "typescript")
    name = args.name or f"rescue-{Path(old_rel).stem}"
    py_exe = "python3" if os.name != "nt" else "python"
    oracle_file = f".dre/starter/oracle.{'mjs' if is_jsts else 'py'}"
    cli_path = Path(__file__).resolve().parents[1] / "dre.py"
    if not args.dry_run:
        _write_workspace(root, dre_dir, name, args, summary, old_rel, new_rel, is_jsts, py_exe, oracle_file, cli_path)
    print(f"DRE quickstart {'(dry-run) ' if args.dry_run else ''}: {name}")
    print(f"  root={root}  old={old_rel} -> new={new_rel}  (mode={args.mode}, tier={args.tier}, lang={lang})")
    print(f"  scan: files={summary['files_scanned']}  lines={summary['non_empty_lines']}  markers={summary['marker_count']}  commits={summary['commit_count']}")
    if summary["hotspots"]:
        h = summary["hotspots"][0]
        print(f"  top hotspot: {h['source']} {h['name']}() ({h['lines']} lines, nesting={h['max_nesting']})")
    print(f"  harness: {'JS/TS (.mjs)' if is_jsts else 'Python (.py)'} starter {'would create' if args.dry_run else 'created'} under .dre/starter/ (runnable immediately)")
    print(f"  one edit: fill CUSTOM_CASES in {oracle_file}, then remove \"starter\": true from .dre/commands.json")
    if is_jsts and shutil.which("node") is None:
        print("  warning: 'node' not found on PATH; install Node.js 18+ to execute the .mjs starter harness.", file=sys.stderr)
    elif is_jsts and (summary["stack"].get("language_counts") or {}).get("typescript", 0) > 0:
        old_target = root / old_rel
        has_tsx = (
            old_target.suffix.lower() == ".tsx"
            if old_target.is_file()
            else any(p.suffix.lower() == ".tsx" for p in old_target.rglob("*.tsx") if "node_modules" not in p.parts)
        )
        if has_tsx:
            print("  ts-runner: .tsx detected — Node cannot import JSX directly; use 'npx tsx', vitest, or compiled JS.")
        else:
            print("  ts-runner: .ts detected — needs Node 22.18+/24+ (or --experimental-strip-types / tsx / ts-node).")
    if git_info(root)["branch"] in ("main", "master"):
        print("  warning: currently on default branch; create a branch/worktree before editing code.", file=sys.stderr)
    print(f"  next: {py_exe} \"{cli_path}\" run baseline_old --root \"{root}\"")
    return 0

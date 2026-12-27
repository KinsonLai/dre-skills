"""Read-only scanning (Python + JS/TS hotspots & stack detection), init, status, and archive."""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

from .common import (
    DRE_DIR,
    JS_TS_EXTS,
    LANG_BY_EXT,
    MARKER_RE,
    SKIP_DIRS,
    _inside_root,
    _subproc,
    canonical_json,
    expand_paths,
    find_root,
    git_info,
    is_overlap,
    load_config,
    now_iso,
    print_teaching_error,
    read_json,
    read_jsonl,
    sha256_bytes,
    sha256_file,
    ts_compact,
    write_json,
)
from .jsts import detect_js_stack, js_hotspots


def _python_hotspots(path: Path, rel: str, text: str) -> list[dict[str, Any]]:
    hotspots: list[dict[str, Any]] = []
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return hotspots

    def _max_depth(node: ast.AST, depth: int = 0) -> int:
        bump = 1 if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)) else 0
        cur = depth + bump
        best = cur
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            best = max(best, _max_depth(child, cur))
        return best

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            length = max(1, end - node.lineno + 1)
            nesting = _max_depth(node)
            branches = sum(
                1
                for sub in ast.walk(node)
                if isinstance(sub, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp))
            )
            if length >= 25 or nesting >= 3 or branches >= 6:
                hotspots.append({
                    "kind": "function",
                    "source": f"code:{rel}:{node.lineno}",
                    "name": node.name,
                    "lines": length,
                    "max_nesting": nesting,
                    "branches": branches,
                })
    return hotspots


def detect_stack(root: Path, files: list[Path]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for f in files:
        lang = LANG_BY_EXT.get(f.suffix.lower())
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    primary = max(counts, key=lambda k: counts[k]) if counts else "unknown"
    hints: list[str] = []
    if (root / "pytest.ini").is_file() or (root / "pyproject.toml").is_file():
        hints.append("pytest")
    if primary == "python":
        hints.append("unittest")
    js_info = detect_js_stack(root, counts)
    hints.extend(js_info["test_runner_hints"])
    if (root / "go.mod").is_file():
        hints.append("go test ./...")
    if (root / "Cargo.toml").is_file():
        hints.append("cargo test")
    out: dict[str, Any] = {
        "primary_language": primary,
        "language_counts": counts,
        "test_runner_hints": list(dict.fromkeys(hints)),
    }
    if counts.get("javascript") or counts.get("typescript") or js_info["module_system"]:
        out["js_ts"] = {
            "has_typescript": js_info["has_typescript"],
            "module_system": js_info["module_system"],
            "package_manager": js_info["package_manager"],
        }
    return out


def _guess_repo_root(target: Path, base: Path) -> Path:
    info = git_info(base)
    if info["toplevel"]:
        return Path(info["toplevel"]).resolve()
    markers = ("pyproject.toml", "pytest.ini", "package.json", "tsconfig.json", "go.mod", "Cargo.toml")
    for anc in (target.parent, *target.parent.parents)[:5]:
        if any((anc / m).is_file() for m in markers):
            return anc.resolve()
    return target.parent


def _scan_commits(target: Path, base: Path, limit: int) -> list[dict[str, str]]:
    commits: list[dict[str, str]] = []
    try:
        cp = _subproc(["git", "log", f"-n{limit}", "--pretty=format:%h\t%s", "--", str(target)], base, timeout=15)
        if cp.returncode == 0:
            for row in cp.stdout.splitlines():
                if "\t" in row:
                    sha, subj = row.split("\t", 1)
                    commits.append({"kind": "commit", "source": f"commit:{sha}", "text": subj[:160]})
    except (OSError, subprocess.SubprocessError):
        pass
    return commits


def analyze_target(target: Path, limit: int = 20) -> dict[str, Any]:
    base = target if target.is_dir() else target.parent
    files = (
        [target]
        if target.is_file()
        else [
            p
            for p in sorted(target.rglob("*"))
            if p.is_file() and not any(part in (SKIP_DIRS | {DRE_DIR}) for part in p.relative_to(target).parts)
        ]
    )
    loc = 0
    markers: list[dict[str, Any]] = []
    file_sizes: list[dict[str, Any]] = []
    hotspots: list[dict[str, Any]] = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = f.relative_to(base).as_posix() if f != base else f.name
        non_empty = 0
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip():
                loc += 1
                non_empty += 1
            m = MARKER_RE.search(line)
            if m:
                markers.append({"kind": "marker", "tag": m.group(1).upper(), "source": f"code:{rel}:{lineno}", "text": line.strip()[:160]})
        file_sizes.append({"file": rel, "non_empty_lines": non_empty})
        ext = f.suffix.lower()
        if ext == ".py":
            hotspots.extend(_python_hotspots(f, rel, text))
        elif ext in JS_TS_EXTS:
            hotspots.extend(js_hotspots(rel, text))

    file_sizes.sort(key=lambda r: (-r["non_empty_lines"], r["file"]))
    hotspots.sort(key=lambda r: (-r["lines"], -r["branches"], r["source"]))
    repo_guess = _guess_repo_root(target, base)
    return {
        "target": str(target),
        "repo_root": str(repo_guess),
        "files_scanned": len(files),
        "non_empty_lines": loc,
        "marker_count": len(markers),
        "commit_count": len(commits := _scan_commits(target, base, limit)),
        "stack": detect_stack(repo_guess, files),
        "largest_files": file_sizes[:5],
        "hotspots": hotspots[:8],
        "markers": markers,
        "commits": commits,
    }


def _suggest_new_path(root: Path, old_rel: str) -> str:
    p = Path(old_rel)
    if p.suffix:
        stem = p.stem
        new_stem = stem.replace("legacy_", "", 1) if stem.startswith("legacy_") and stem != "legacy_" else f"{stem}_clean"
        candidate = p.with_name((f"{stem}_clean" if new_stem == stem else new_stem) + p.suffix)
    else:
        name = p.name
        new_name = name.replace("legacy_", "", 1) if name.startswith("legacy_") and name != "legacy_" else f"{name}_clean"
        if new_name == name:
            new_name = "core" if name == "legacy" else f"{name}_clean"
        candidate = p.with_name(new_name)
    if (root / candidate).resolve() == (root / old_rel).resolve():
        candidate = p.with_name(f"{p.name}_v2")
    return candidate.as_posix()


_LAYOUT_ROOTS = {"src", "lib", "source", "python"}


def _module_candidates(parts: list[str]) -> set[str]:
    """Module names a path can be imported by, across common layouts.

    ``src/legacy_billing/pricing.py`` is imported as
    ``legacy_billing.pricing`` (src-layout: the layout root is on
    sys.path, not part of the package name), while a flat
    ``legacy_billing/pricing.py`` keeps its full dotted path. Both
    forms are candidates; only exact segment matches are forbidden,
    so ``legacy_billing_helpers`` or ``billing.legacy_billing_utils``
    are not false-positived.
    """
    valid = lambda segs: bool(segs) and all(re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", s) for s in segs)
    cands: set[str] = set()
    if valid(parts):
        cands.add(".".join(parts))
    # Layout-root suffix stays importable even when an ancestor dir is
    # not a valid identifier (packages/my-app/src/legacy_billing).
    for i, seg in enumerate(parts[:-1]):
        if seg in _LAYOUT_ROOTS and valid(parts[i + 1 :]):
            cands.add(".".join(parts[i + 1 :]))
    if parts[-1] in ("__init__", "index") and len(parts) >= 2:
        cands |= _module_candidates(parts[:-1])
    # Parent packages: importing legacy_billing executes its __init__
    # even when the configured old core is a single file inside it.
    for cand in list(cands):
        segs = cand.split(".")
        for k in range(1, len(segs)):
            if segs[:k] != [segs[0]] or segs[0] not in _LAYOUT_ROOTS:
                cands.add(".".join(segs[:k]))
    return {c for c in cands if c not in _LAYOUT_ROOTS}


def _path_parts(rel: str) -> list[str]:
    p = Path(rel)
    stem = p.with_suffix("") if p.suffix in (".py", *JS_TS_EXTS) else p
    return [x for x in stem.parts if x not in ("", ".")]


def _derive_module_names(root: Path, rel_paths: list[str], exclude_paths: list[str] | None = None) -> list[str]:
    excluded: set[str] = set()
    for ep in exclude_paths or []:
        excluded |= _module_candidates(_path_parts(ep))
    mods: set[str] = set()
    for rel in rel_paths:
        parts = _path_parts(rel)
        if not parts:
            continue
        cands = _module_candidates(parts)
        # A configured directory: every module file inside it is also
        # importable by its layout-relative name (src/legacy_billing/
        # pricing.py -> legacy_billing.pricing), even when the config
        # only names the directory.
        target = root / rel
        if target.is_dir():
            for f in sorted(target.rglob("*")):
                if f.is_file() and f.suffix in (".py", *JS_TS_EXTS) and "node_modules" not in f.parts:
                    try:
                        frel = f.relative_to(root).as_posix()
                    except ValueError:
                        continue
                    cands |= _module_candidates(_path_parts(frel))
        mods |= {c for c in cands if c not in excluded}
        for seg in parts:
            if seg in ("legacy", "old") and seg not in excluded:
                mods.add(seg)
    return sorted(mods)


def cmd_scan(args: argparse.Namespace) -> int:
    target = Path(args.path).resolve()
    if not target.exists():
        print_teaching_error(f"path does not exist: {target}", "scan needs an existing file or directory.", "check the path and re-run 'dre.py scan <path>'.")
        return 2
    summary = analyze_target(target, limit=args.limit)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            for item in summary["markers"] + summary["commits"]:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    stack = summary["stack"]
    print(f"DRE scan: {target}")
    print(f"  files={summary['files_scanned']}  non_empty_lines={summary['non_empty_lines']}  markers={summary['marker_count']}  git_commits={summary['commit_count']}  lang={stack['primary_language']}")
    if stack["test_runner_hints"]:
        print(f"  Test runners: {', '.join(stack['test_runner_hints'])}")
    if summary["largest_files"]:
        print(f"  Largest files: {', '.join(str(r['file']) + ' (' + str(r['non_empty_lines']) + 'L)' for r in summary['largest_files'][:3])}")
    if summary["hotspots"]:
        print("  Complexity hotspots (good oracle/harvest starting points):")
        for h in summary["hotspots"][:5]:
            print(f"    - {h['source']} {h['name']}()  {h['lines']} lines, nesting={h['max_nesting']}, branches={h['branches']}")
    if summary["markers"]:
        print("  Patch markers (verify before adding to ledger):")
        for item in summary["markers"][:25]:
            print(f"    - [{item['tag']}] {item['source']}: {item['text']}")
        if len(summary["markers"]) > 25:
            print(f"    ... ({len(summary['markers']) - 25} more)")
    if summary["commits"]:
        print("  Recent commits touching target:")
        for item in summary["commits"][:15]:
            print(f"    - {item['source']}: {item['text']}")
    if args.out:
        print(f"  Wrote candidates to: {args.out}")
    print("  Next: run 'dre.py quickstart <path>' to generate a runnable lite starter harness.")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
    dre_dir = root / DRE_DIR
    if (dre_dir / "config.json").exists() and not args.force:
        print_teaching_error(f"{dre_dir / 'config.json'} already exists", "refusing to overwrite an active DRE workspace.", "pass --force to reinitialize, or run 'dre.py doctor'.")
        return 2
    old_paths, new_paths = list(args.old_core or []), list(args.new_core or [])
    if not old_paths or not new_paths:
        print_teaching_error("--old-core and --new-core are required", "DRE needs non-overlapping old and new core paths for firewall enforcement.", "pass both --old-core <old> and --new-core <new>.")
        return 2
    overlap = is_overlap(root, old_paths, new_paths)
    if overlap:
        print_teaching_error(f"old/new paths overlap: {overlap}", "the new core must live at a separate path so it can be firewalled and compared against old.", "choose a non-overlapping --new-core (e.g. 'core' instead of 'old/sub').")
        return 2
    if args.tier == "strict" and (len({args.operator, args.verifier}) < 2 or args.verifier == args.builder):
        print_teaching_error("strict tier requires distinct verifier", "self-certification defeats non-honor-system proof (verifier must differ from both operator and builder).", "pass distinct --operator, --builder, and --verifier IDs (or use --tier lite).")
        return 2
    info = git_info(root)
    branch_warning = info["branch"] in ("main", "master")
    if branch_warning:
        print("warning: currently on default branch; isolate work on a branch/worktree before destructing.", file=sys.stderr)
    inferred_mods = _derive_module_names(root, old_paths, new_paths) if not args.no_infer_modules else []
    (dre_dir / "evidence").mkdir(parents=True, exist_ok=True)
    (dre_dir / "archive").mkdir(parents=True, exist_ok=True)
    cfg = {
        "name": args.name,
        "tier": args.tier,
        "mode": args.mode,
        "created_at": now_iso(),
        "git_branch_at_init": info["branch"],
        "branch_warning": branch_warning,
        "core": {
            "old_paths": old_paths,
            "new_paths": new_paths,
            "allowed_paths": list(args.allowed_path or new_paths),
            "forbidden_modules": sorted(set(list(args.forbidden_module or []) + inferred_mods)),
            "infer_forbidden_modules": not args.no_infer_modules,
            "forbidden_patterns": list(args.forbidden or []),
            "allow_dynamic_imports": False,
        },
        "owners": {"operator": args.operator, "builder": args.builder, "verifier": args.verifier},
        "oracle": {"negative_control": None},
        "rollback": {"strategy": "git revert / restore from sealed archive", "rehearsed": False, "triggers": []},
    }
    write_json(dre_dir / "config.json", cfg)
    for rel, default in (("commands.json", {}), ("results.json", {}), ("conformance.json", {"discrepancies_triaged": False, "unexplained_discrepancies": 0})):
        if not (dre_dir / rel).exists():
            write_json(dre_dir / rel, default)
    if not (dre_dir / "ledger.jsonl").exists():
        (dre_dir / "ledger.jsonl").write_text("", encoding="utf-8")
    print(f"Initialized DRE workspace at {dre_dir} (mode={args.mode}, tier={args.tier})")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    dre_dir = root / DRE_DIR
    cfg = load_config(root)
    ledger = read_jsonl(dre_dir / "ledger.jsonl")
    archive = read_json(dre_dir / "archive.json") if (dre_dir / "archive.json").is_file() else None
    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    proof = read_json(dre_dir / "proof.json") if (dre_dir / "proof.json").is_file() else None
    verifier = read_json(dre_dir / "verifier.json") if (dre_dir / "verifier.json").is_file() else None
    out = {
        "name": cfg["name"],
        "mode": cfg["mode"],
        "tier": cfg["tier"],
        "branch": git_info(root)["branch"],
        "archive_sealed": bool(archive and archive.get("sealed")),
        "archive_sha256": archive.get("sha256") if archive else None,
        "ledger_total": len(ledger),
        "ledger_open": sum(1 for r in ledger if r.get("status") == "open"),
        "results": {k: bool(v.get("passed")) for k, v in results.items()},
        "proof_verdict": proof.get("verdict") if proof else None,
        "bundle_sha256": proof.get("bundle_sha256") if proof else None,
        "verifier_signed": bool(verifier and verifier.get("signed")),
        "verifier_matches_bundle": bool(proof and verifier and verifier.get("signed") and verifier.get("bundle_sha256") == proof.get("bundle_sha256")),
    }
    if args.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"DRE: {out['name']}  mode={out['mode']}  tier={out['tier']}  branch={out['branch']}")
    print(f"  archive: sealed={out['archive_sealed']}  sha256={(out['archive_sha256'] or '-')[:12]}")
    print(f"  ledger:  total={out['ledger_total']}  open={out['ledger_open']}")
    print(f"  results: {out['results'] or 'none'}")
    print(f"  proof:   verdict={out['proof_verdict'] or 'none'}  signed={out['verifier_signed']}  hash_match={out['verifier_matches_bundle']}")
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    old_paths = cfg["core"]["old_paths"]
    for rel in old_paths:
        try:
            _inside_root(root, rel)
        except ValueError as exc:
            print_teaching_error(str(exc), "archive only seals paths inside the project root.", "fix core.old_paths in .dre/config.json.")
            return 2
    files = expand_paths(root, old_paths)
    if not files:
        print_teaching_error("no files found under core.old_paths to archive", "DRE requires a sealed snapshot before destructing old code.", "verify core.old_paths in .dre/config.json.")
        return 1
    stamp = ts_compact()
    short = sha256_bytes(canonical_json([f.relative_to(root).as_posix() for f in files]))[:8]
    tar_path = root / DRE_DIR / "archive" / f"legacy-{stamp}-{short}.tar.gz"
    if tar_path.exists():
        print_teaching_error(f"refusing to overwrite existing archive {tar_path}", "archives are immutable historical snapshots.", "wait a second or inspect .dre/archive.json.")
        return 1
    tar_path.parent.mkdir(parents=True, exist_ok=True)
    rel_list = []
    with tarfile.open(tar_path, "w:gz") as tf:
        for f in files:
            rel = f.relative_to(root).as_posix()
            rel_list.append(rel)
            tf.add(f, arcname=rel)
    digest = sha256_file(tar_path)
    meta = {
        "created_at": now_iso(),
        "archive_path": tar_path.relative_to(root).as_posix(),
        "sha256": digest,
        "file_count": len(rel_list),
        "files": rel_list,
        "git_head": git_info(root)["head"],
        "sealed": True,
    }
    write_json(root / DRE_DIR / "archive.json", meta)
    print(f"ARCHIVE PASS: {meta['archive_path']} ({len(rel_list)} files, sha256={digest})")
    return 0

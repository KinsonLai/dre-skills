#!/usr/bin/env python3
"""dre.py — Zero-dependency helper CLI for Destruct and Reconstruct Engineering.

Supports the full progressive-rigor lifecycle (lite / standard / strict) across
full-core, partial (blast-radius guardrails), and cbse modes:
  scan, quickstart, init, status, archive, firewall, blast-radius,
  audit-commands, run, bench, structure, extension, proof,
  pack-verifier, verify, check-proof.

Python 3.10+ standard library only.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DRE_DIR = ".dre"
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".venv", "venv", "dist", "build"}
MARKER_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX|WORKAROUND|BUG|KLUDGE)\b", re.IGNORECASE)
COST_FIELDS = ("files_touched", "modules_touched", "core_files_touched", "public_changes", "loc_changed")
PACKET_EXCLUDED_FILES = {"VERIFIER_TASK.md", "verifier.json", "verifier-rerun.log"}
SHELL_META_RE = re.compile(r"(&&|\|\||[;|`<>]|\$\(|\n)")
SUSPICIOUS_CMD_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("network fetch tool", re.compile(r"\b(curl|wget|nc|netcat|ssh|scp|ftp|Invoke-WebRequest|iwr|irm)\b", re.IGNORECASE)),
    ("destructive or privilege command", re.compile(r"\b(rm\s+-[a-z]*r[a-z]*f|rm\s+-f|rmdir\s+/s|sudo|chmod|chown|mkfs|dd\s+if=)\b", re.IGNORECASE)),
    ("inline shell wrapper", re.compile(r"\b(sh|bash|zsh|cmd|powershell|pwsh)\s+(-c|-Command|/c|-EncodedCommand|-enc)\b", re.IGNORECASE)),
    ("dynamic code execution", re.compile(r"\b(eval|exec|os\.system|subprocess\.(run|Popen|call))\b")),
    ("environment secret reference", re.compile(r"(\$[A-Z_]*(KEY|TOKEN|SECRET|PASS|CRED)|%[A-Z_]*(KEY|TOKEN|SECRET|PASS|CRED)%)", re.IGNORECASE)),
]
LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".cs": "csharp",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
}
FIREWALL_CAVEAT = (
    "static AST + pattern check only (not a runtime sandbox); "
    "pair with runtime isolation and independent verifier review"
)


class CommandSafetyError(RuntimeError):
    """Raised when a configured command violates default argv-only execution."""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ts_compact() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{i}: invalid JSONL: {exc}") from exc
    return rows


def find_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    env_root = os.environ.get("DRE_ROOT")
    if env_root:
        return Path(env_root).resolve()
    cur = Path.cwd().resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / DRE_DIR / "config.json").is_file():
            return candidate
    raise SystemExit("error: could not find .dre/config.json (use --root or run 'dre.py quickstart')")


def load_config(root: Path) -> dict[str, Any]:
    cfg_path = root / DRE_DIR / "config.json"
    if not cfg_path.is_file():
        raise SystemExit(f"error: missing {cfg_path}")
    return read_json(cfg_path)


def _subproc(cmd: list[str], cwd: Path, timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
    )


def git_info(root: Path) -> dict[str, str | None]:
    def _run(args: list[str]) -> str | None:
        try:
            cp = _subproc(["git", *args], root, timeout=10)
            return cp.stdout.strip() if cp.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    return {
        "branch": _run(["rev-parse", "--abbrev-ref", "HEAD"]),
        "head": _run(["rev-parse", "HEAD"]),
        "toplevel": _run(["rev-parse", "--show-toplevel"]),
    }


def _inside_root(root: Path, rel: str) -> Path:
    candidate = (root / rel).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"path escapes project root: {rel!r}")
    return candidate


def expand_paths(root: Path, rel_paths: list[str]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for rel in rel_paths:
        target = (root / rel).resolve()
        if not target.exists():
            continue
        items = [target] if target.is_file() else [
            p for p in sorted(target.rglob("*"))
            if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(target).parts)
        ]
        for p in items:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                files.append(rp)
    return files


def is_overlap(root: Path, old_paths: list[str], new_paths: list[str]) -> list[tuple[str, str]]:
    hits = []
    for o in old_paths:
        op = (root / o).resolve()
        for n in new_paths:
            np = (root / n).resolve()
            if op == np or op in np.parents or np in op.parents:
                hits.append((o, n))
    return hits


def parse_last_json(text: str) -> dict[str, Any]:
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            return json.loads(line)
    return json.loads(text.strip())


def format_cmd(cmd: Any) -> str:
    if isinstance(cmd, list):
        return " ".join(shlex.quote(str(x)) for x in cmd)
    return str(cmd)


def run_cmd(
    cmd: Any,
    cwd: Path,
    timeout: int = 300,
    *,
    allow_shell: bool = False,
    entry_shell: bool = False,
) -> tuple[subprocess.CompletedProcess[str], bool]:
    """Execute a command safely. Argv lists run with shell=False by default.

    String commands require BOTH entry_shell=True (\"shell\": true in JSON)
    AND allow_shell=True (--allow-shell CLI flag).
    """
    if isinstance(cmd, list):
        if not cmd or not all(isinstance(x, str) and len(x) > 0 for x in cmd):
            raise CommandSafetyError("argv command must be a non-empty list of non-empty strings")
        cp = subprocess.run(
            cmd,
            cwd=str(cwd),
            shell=False,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout,
        )
        return cp, False
    if isinstance(cmd, str):
        if not entry_shell:
            raise CommandSafetyError(
                f"refusing string command without explicit shell opt-in: {cmd!r}. "
                "Convert it to an argv list (e.g. [\"python3\", \"script.py\"]), "
                "or set \"shell\": true and pass --allow-shell."
            )
        if not allow_shell:
            raise CommandSafetyError(
                f"command requests \"shell\": true ({cmd!r}); "
                "inspect it with 'dre.py audit-commands' and re-run with --allow-shell."
            )
        cp = subprocess.run(
            cmd,
            cwd=str(cwd),
            shell=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=timeout,
        )
        return cp, True
    raise CommandSafetyError(f"command must be an argv list or string, got {type(cmd).__name__}")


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
            d = _max_depth(child, cur)
            if d > best:
                best = d
        return best

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            length = max(1, end - node.lineno + 1)
            nesting = _max_depth(node)
            branches = sum(
                1 for sub in ast.walk(node)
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
    if (root / "package.json").is_file():
        hints.append("npm test")
    if (root / "go.mod").is_file():
        hints.append("go test ./...")
    if (root / "Cargo.toml").is_file():
        hints.append("cargo test")
    return {"primary_language": primary, "language_counts": counts, "test_runner_hints": hints}


def analyze_target(target: Path, limit: int = 20) -> dict[str, Any]:
    base = target if target.is_dir() else target.parent
    files = [target] if target.is_file() else [
        p for p in sorted(target.rglob("*"))
        if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(target).parts)
    ]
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
                markers.append({
                    "kind": "marker",
                    "tag": m.group(1).upper(),
                    "source": f"code:{rel}:{lineno}",
                    "text": line.strip()[:160],
                })
        file_sizes.append({"file": rel, "non_empty_lines": non_empty})
        if f.suffix.lower() == ".py":
            hotspots.extend(_python_hotspots(f, rel, text))

    file_sizes.sort(key=lambda r: (-r["non_empty_lines"], r["file"]))
    hotspots.sort(key=lambda r: (-r["lines"], -r["branches"], r["source"]))

    commits: list[dict[str, str]] = []
    try:
        cp = _subproc(
            ["git", "log", f"-n{limit}", "--pretty=format:%h\t%s", "--", str(target)],
            base,
            timeout=15,
        )
        if cp.returncode == 0:
            for row in cp.stdout.splitlines():
                if "\t" in row:
                    sha, subj = row.split("\t", 1)
                    commits.append({"kind": "commit", "source": f"commit:{sha}", "text": subj[:160]})
    except (OSError, subprocess.SubprocessError):
        pass

    # When no git root exists, default to target.parent (or walk up to a project marker file).
    repo_guess = target.parent
    info = git_info(base)
    if info["toplevel"]:
        repo_guess = Path(info["toplevel"]).resolve()
    else:
        for anc in (target.parent, *target.parent.parents)[:5]:
            if any((anc / m).is_file() for m in ("pyproject.toml", "pytest.ini", "package.json", "go.mod", "Cargo.toml")):
                repo_guess = anc.resolve()
                break
    stack = detect_stack(repo_guess, files)

    return {
        "target": str(target),
        "repo_root": str(repo_guess),
        "files_scanned": len(files),
        "non_empty_lines": loc,
        "marker_count": len(markers),
        "commit_count": len(commits),
        "stack": stack,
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
        if new_stem == stem:
            new_stem = f"{stem}_clean"
        candidate = p.with_name(new_stem + p.suffix)
    else:
        name = p.name
        new_name = name.replace("legacy_", "", 1) if name.startswith("legacy_") and name != "legacy_" else f"{name}_clean"
        if new_name == name or (name == "legacy" and new_name == "legacy"):
            new_name = "core" if name == "legacy" else f"{name}_clean"
        candidate = p.with_name(new_name)
    if (root / candidate).resolve() == (root / old_rel).resolve():
        candidate = p.with_name(f"{p.name}_v2")
    return candidate.as_posix()


def _derive_module_names(root: Path, rel_paths: list[str], exclude_paths: list[str] | None = None) -> list[str]:
    """Derive conservative Python module prefixes from old_paths without overlapping new_paths."""
    excluded: set[str] = set()
    for ep in exclude_paths or []:
        p = Path(ep)
        parts = list(p.with_suffix("").parts if p.suffix == ".py" else p.parts)
        parts = [x for x in parts if x not in ("", ".")]
        if parts:
            excluded.add(".".join(parts))
            excluded.add(parts[0])
    mods: set[str] = set()
    for rel in rel_paths:
        p = Path(rel)
        parts = list(p.with_suffix("").parts if p.suffix == ".py" else p.parts)
        parts = [x for x in parts if x not in ("", ".")]
        if not parts:
            continue
        dotted = ".".join(parts)
        if all(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", seg) for seg in parts):
            if dotted not in excluded:
                mods.add(dotted)
            if len(parts) == 1 and parts[0] not in excluded:
                mods.add(parts[0])
            elif len(parts) >= 2 and parts[-1] == "__init__":
                parent = ".".join(parts[:-1])
                if parent and parent not in excluded:
                    mods.add(parent)
            # Also block importing an immediately-named legacy package segment when distinct from new_paths.
            for seg in parts:
                if seg in ("legacy", "old") and seg not in excluded:
                    mods.add(seg)
    return sorted(mods)


def cmd_scan(args: argparse.Namespace) -> int:
    target = Path(args.path).resolve()
    if not target.exists():
        print(f"error: path does not exist: {target}", file=sys.stderr)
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
    print(
        f"  files={summary['files_scanned']}  non_empty_lines={summary['non_empty_lines']}  "
        f"markers={summary['marker_count']}  git_commits={summary['commit_count']}  "
        f"lang={stack['primary_language']}"
    )
    if summary["largest_files"]:
        top = ", ".join(f"{r['file']} ({r['non_empty_lines']}L)" for r in summary["largest_files"][:3])
        print(f"  Largest files: {top}")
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
    print("  Next: run 'dre.py quickstart <path>' to generate a ready-to-edit .dre/ scaffold, or harvest K-xxx rules first.")
    return 0


def cmd_quickstart(args: argparse.Namespace) -> int:
    target = Path(args.path).resolve()
    if not target.exists():
        print(f"error: path does not exist: {target}", file=sys.stderr)
        return 2
    summary = analyze_target(target, limit=args.limit)
    root = Path(args.root).resolve() if args.root else Path(summary["repo_root"]).resolve()
    try:
        old_rel = target.relative_to(root).as_posix()
    except ValueError:
        root = target.parent
        old_rel = target.relative_to(root).as_posix()
    if old_rel in ("", "."):
        if target.parent == target:
            print("error: cannot scaffold filesystem root; pass a module path", file=sys.stderr)
            return 2
        root = target.parent
        old_rel = target.name

    new_rel = args.new_core if args.new_core else _suggest_new_path(root, old_rel)
    overlap = is_overlap(root, [old_rel], [new_rel])
    if overlap:
        print(f"error: old/new paths overlap: {overlap} (pass --new-core)", file=sys.stderr)
        return 2

    dre_dir = root / DRE_DIR
    if (dre_dir / "config.json").exists() and not args.force and not args.dry_run:
        print(f"error: {dre_dir / 'config.json'} already exists (use --force to overwrite)", file=sys.stderr)
        return 2

    name = args.name or f"rescue-{Path(old_rel).stem}"
    forbidden_mods = _derive_module_names(root, [old_rel], [new_rel])
    forbidden_pats = sorted({old_rel, *(f"from {m}" for m in forbidden_mods), *(f"import {m}" for m in forbidden_mods)})
    test_hints = summary["stack"]["test_runner_hints"] or ["<your-test-runner>"]
    hint_text = ", ".join(test_hints)
    py_exe = "python3" if os.name != "nt" else "python"

    cfg = {
        "name": name,
        "tier": args.tier,
        "mode": args.mode,
        "created_at": now_iso(),
        "git_branch_at_init": git_info(root)["branch"],
        "branch_warning": git_info(root)["branch"] in ("main", "master"),
        "stack": summary["stack"],
        "core": {
            "old_paths": [old_rel],
            "new_paths": [new_rel],
            "allowed_paths": [new_rel] if args.mode != "partial" else [new_rel, old_rel],
            "forbidden_modules": forbidden_mods,
            "forbidden_patterns": forbidden_pats,
            "allow_dynamic_imports": False,
        },
        "owners": {
            "operator": args.operator,
            "builder": args.builder,
            "verifier": args.verifier,
        },
        "oracle": {
            "negative_control": "pending: run negative_control command to prove the oracle fails on a mutation",
        },
        "rollback": {
            "strategy": "git revert / restore from sealed archive",
            "rehearsed": False,
            "triggers": ["unexpected differential mismatch", "error rate spike", "test suite failure"],
        },
    }

    commands = {
        "baseline_old": {
            "configured": False,
            "cmd": [py_exe, "-c", f"import sys; sys.exit('TODO: configure baseline_old in .dre/commands.json (hint: {hint_text})')"],
            "timeout": 180,
            "hint": f"Run your characterization/golden oracle against {old_rel} (argv list, no shell=True).",
        },
        "baseline_new": {
            "configured": False,
            "cmd": [py_exe, "-c", f"import sys; sys.exit('TODO: configure baseline_new in .dre/commands.json (hint: {hint_text})')"],
            "timeout": 180,
            "hint": f"Run the SAME oracle against {new_rel}.",
        },
        "differential": {
            "configured": False,
            "cmd": [py_exe, "-c", "import sys; sys.exit('TODO: configure differential in .dre/commands.json')"],
            "timeout": 180,
            "hint": f"Feed identical inputs to {old_rel} and {new_rel}; compare outputs and errors.",
        },
        "negative_control": {
            "configured": False,
            "cmd": [py_exe, "-c", "import sys; sys.exit('TODO: configure negative_control in .dre/commands.json')"],
            "timeout": 180,
            "hint": (
                "Copy new core to a temp dir, mutate one rule, run the oracle subprocess on it, "
                "and print a final JSON line: "
                "{\"mutation_detected\": true, \"baseline_exit_code\": 0, \"mutated_exit_code\": 1, \"oracle_command\": [...]}"
            ),
        },
    }

    ledger_rows: list[dict[str, Any]] = []
    for idx, marker in enumerate(summary["markers"][:25], 1):
        ledger_rows.append({
            "id": f"K-{idx:03d}",
            "statement": f"[VERIFY] Review {marker['tag']} at {marker['source']}: {marker['text']}",
            "kind": "contract",
            "risk": "medium",
            "evidence": "E0",
            "sources": [marker["source"]],
            "disposition": "pending",
            "status": "open",
            "oracle": [],
            "new_core": [],
            "owner": args.operator,
        })
    if not ledger_rows:
        ledger_rows.append({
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
            "owner": args.operator,
        })

    benchmark_tpl = {
        "configured": False,
        "command": [py_exe, "-c", "import sys; sys.exit('TODO: configure benchmark command returning JSON metrics')"],
        "variants": {"old": "old", "new": "new"},
        "samples": 9,
        "warmups": 1,
        "timeout": 180,
        "seed": 42,
        "resamples": 1000,
        "min_improvement": 0.10,
        "max_regression": 0.05,
        "min_improved_primary": 1,
        "metrics": {"p50_ms": {"direction": "lower", "primary": True}},
        "note": "Validate correctness checksum inside benchmark command BEFORE timing.",
    }
    structure_tpl = {
        "configured": False,
        "command": [py_exe, "-c", "import sys; sys.exit('TODO: configure structure metrics command returning JSON')"],
        "variants": {"old": "old", "new": "new"},
        "timeout": 60,
        "min_improvement": 0.05,
        "max_regression": 0.05,
        "min_improved_primary": 2,
        "metrics": {
            "core_loc": {"direction": "lower", "primary": True},
            "core_complexity": {"direction": "lower", "primary": True},
        },
        "note": "Apply identical counting/exclusion rules to old and new.",
    }
    extension_tpl = {
        "configured": False,
        "min_drills": 1,
        "drills": [],
        "note": "Add an unmerged extension drill diff comparing all 5 cost fields on old vs new.",
    }
    rollback_tpl = {
        "strategy": "git revert / restore from sealed archive",
        "rehearsed": False,
        "triggers": ["unexpected differential mismatch", "error rate spike", "test suite failure"],
        "revert_steps": ["Switch runtime routing back to archived/old path", "Re-run baseline_old"],
    }
    readme_text = (
        f"# DRE Workspace: {name}\n\n"
        f"- Mode: `{args.mode}` · Tier: `{args.tier}` · Detected stack: `{summary['stack']['primary_language']}`\n"
        f"- Old path: `{old_rel}`\n"
        f"- Suggested new path: `{new_rel}`\n"
        f"- Pre-seeded ledger candidates: `{len(ledger_rows)}` open `E0` row(s) (verify manually — none are marked covered)\n\n"
        "## Next 3 Commands\n\n"
        f"1. Isolate on a branch (if not already): `git checkout -b dre/{name}`\n"
        "2. Archive the old code before touching it:\n"
        f"   `{py_exe} {Path(__file__).resolve()} archive --root \"{root}\"`\n"
        "3. Edit `.dre/commands.json` (flip `configured: true` with real argv lists), verify `.dre/ledger.jsonl`, then run:\n"
        f"   `{py_exe} {Path(__file__).resolve()} audit-commands --root \"{root}\"`\n"
        f"   `{py_exe} {Path(__file__).resolve()} run baseline_old --root \"{root}\"`\n"
        f"   `{py_exe} {Path(__file__).resolve()} run negative_control --root \"{root}\"`\n"
    )

    planned = [
        "config.json", "commands.json", "ledger.jsonl", "decisions.jsonl",
        "conformance.json", "benchmark.json", "structure.json", "extension.json",
        "rollback.json", "README.md",
    ]
    if not args.dry_run:
        (dre_dir / "evidence").mkdir(parents=True, exist_ok=True)
        (dre_dir / "archive").mkdir(parents=True, exist_ok=True)
        write_json(dre_dir / "config.json", cfg)
        write_json(dre_dir / "commands.json", commands)
        write_json(dre_dir / "conformance.json", {"discrepancies_triaged": False, "unexplained_discrepancies": 0})
        write_json(dre_dir / "benchmark.json", benchmark_tpl)
        write_json(dre_dir / "structure.json", structure_tpl)
        write_json(dre_dir / "extension.json", extension_tpl)
        write_json(dre_dir / "rollback.json", rollback_tpl)
        (dre_dir / "ledger.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ledger_rows),
            encoding="utf-8",
        )
        if not (dre_dir / "decisions.jsonl").exists():
            (dre_dir / "decisions.jsonl").write_text("", encoding="utf-8")
        if not (dre_dir / "results.json").exists():
            write_json(dre_dir / "results.json", {})
        (dre_dir / "README.md").write_text(readme_text, encoding="utf-8")

    print(f"DRE quickstart {'(dry-run) ' if args.dry_run else ''}: {name}")
    print(f"  root={root}")
    print(f"  old_core={old_rel}  ->  new_core={new_rel}  (mode={args.mode}, tier={args.tier})")
    print(
        f"  scan: files={summary['files_scanned']}  lines={summary['non_empty_lines']}  "
        f"markers={summary['marker_count']}  commits={summary['commit_count']}  "
        f"lang={summary['stack']['primary_language']}"
    )
    if summary["hotspots"]:
        h = summary["hotspots"][0]
        print(f"  top hotspot: {h['source']} {h['name']}() ({h['lines']} lines, nesting={h['max_nesting']})")
    print(f"  ledger seeded: {len(ledger_rows)} open E0 candidate(s) (manual review required)")
    print(f"  forbidden_modules: {forbidden_mods or '(none inferred — configure manually)'}")
    print(f"  scaffold {'would create' if args.dry_run else 'created'} under {dre_dir}: {', '.join(planned)}")
    print("  note: starter commands/plans have \"configured\": false so they fail loudly until you replace them.")
    if git_info(root)["branch"] in ("main", "master"):
        print("  warning: currently on default branch; create a branch/worktree before editing code.", file=sys.stderr)
    print(f"  next: {py_exe} \"{Path(__file__).resolve()}\" archive --root \"{root}\"")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
    dre_dir = root / DRE_DIR
    if (dre_dir / "config.json").exists() and not args.force:
        print(f"error: {dre_dir / 'config.json'} already exists (use --force to overwrite)", file=sys.stderr)
        return 2
    old_paths = list(args.old_core or [])
    new_paths = list(args.new_core or [])
    if not old_paths or not new_paths:
        print("error: --old-core and --new-core are required", file=sys.stderr)
        return 2
    overlap = is_overlap(root, old_paths, new_paths)
    if overlap:
        print(f"error: old/new paths overlap: {overlap}", file=sys.stderr)
        return 2
    if args.tier == "strict":
        if len({args.operator, args.verifier}) < 2 or args.verifier == args.builder:
            print("error: strict tier requires verifier != operator and verifier != builder", file=sys.stderr)
            return 2

    info = git_info(root)
    branch_warning = info["branch"] in ("main", "master")
    if branch_warning:
        print("warning: currently on default branch; isolate work on a branch/worktree before destructing.", file=sys.stderr)

    inferred_mods = _derive_module_names(root, old_paths, new_paths) if not args.no_infer_modules else []
    forbidden_mods = sorted(set(list(args.forbidden_module or []) + inferred_mods))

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
            "forbidden_modules": forbidden_mods,
            "forbidden_patterns": list(args.forbidden or []),
            "allow_dynamic_imports": False,
        },
        "owners": {
            "operator": args.operator,
            "builder": args.builder,
            "verifier": args.verifier,
        },
        "oracle": {
            "negative_control": None,
        },
        "rollback": {
            "strategy": "git revert / restore from sealed archive",
            "rehearsed": False,
            "triggers": [],
        },
    }
    write_json(dre_dir / "config.json", cfg)
    for rel, default in (
        ("commands.json", {}),
        ("results.json", {}),
        ("conformance.json", {"discrepancies_triaged": False, "unexplained_discrepancies": 0}),
    ):
        p = dre_dir / rel
        if not p.exists():
            write_json(p, default)
    ledger = dre_dir / "ledger.jsonl"
    if not ledger.exists():
        ledger.write_text("", encoding="utf-8")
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
        "verifier_matches_bundle": bool(
            proof and verifier and verifier.get("signed") and verifier.get("bundle_sha256") == proof.get("bundle_sha256")
        ),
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
            print(f"error: {exc}", file=sys.stderr)
            return 2
    files = expand_paths(root, old_paths)
    if not files:
        print("error: no files found under core.old_paths to archive", file=sys.stderr)
        return 1
    stamp = ts_compact()
    short = sha256_bytes(canonical_json([f.relative_to(root).as_posix() for f in files]))[:8]
    tar_path = root / DRE_DIR / "archive" / f"legacy-{stamp}-{short}.tar.gz"
    if tar_path.exists():
        print(f"error: refusing to overwrite existing archive {tar_path}", file=sys.stderr)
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


def _const_str(node: ast.AST, str_consts: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in str_consts:
        return str_consts[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _const_str(node.left, str_consts)
        right = _const_str(node.right, str_consts)
        if left is not None and right is not None:
            return left + right
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "join"
        and isinstance(node.func.value, ast.Constant)
        and isinstance(node.func.value.value, str)
        and len(node.args) == 1
        and isinstance(node.args[0], (ast.List, ast.Tuple))
    ):
        parts = [_const_str(elt, str_consts) for elt in node.args[0].elts]
        if all(p is not None for p in parts):
            return node.func.value.value.join(p for p in parts if p is not None)
    return None


def _matches_module(candidate: str, forbidden_mods: list[str]) -> str | None:
    norm = candidate.replace("\\", "/").replace("/", ".").strip(".")
    for fm in forbidden_mods:
        fm_norm = fm.strip(".")
        if not fm_norm:
            continue
        if norm == fm_norm or norm.startswith(fm_norm + ".") or f".{fm_norm}." in f".{norm}.":
            return fm
        if norm.endswith("." + fm_norm):
            return fm
    return None


def _matches_path_like(candidate: str, forbidden_mods: list[str], old_paths: list[str]) -> str | None:
    hit = _matches_module(candidate, forbidden_mods)
    if hit:
        return hit
    norm = candidate.replace("\\", "/")
    for op in old_paths:
        op_norm = op.replace("\\", "/").rstrip("/")
        if op_norm and (op_norm in norm or norm.endswith(op_norm)):
            return op
    return None


def _ast_firewall_errors(
    rel: str,
    text: str,
    forbidden_mods: list[str],
    old_paths: list[str],
    allow_dynamic: bool,
) -> list[str]:
    errs: list[str] = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno or 1}: Python syntax error prevents AST firewall check: {exc.msg}"]

    importlib_aliases: set[str] = {"importlib"}
    import_module_aliases: set[str] = set()
    importlib_util_aliases: set[str] = set()
    runpy_aliases: set[str] = {"runpy"}
    sys_aliases: set[str] = {"sys"}
    builtins_aliases: set[str] = {"builtins"}
    dunder_import_aliases: set[str] = {"__import__"}
    str_consts: dict[str, str] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                as_name = alias.asname or alias.name.split(".")[0]
                if alias.name == "importlib":
                    importlib_aliases.add(as_name)
                elif alias.name == "importlib.util":
                    importlib_util_aliases.add(as_name)
                elif alias.name == "runpy":
                    runpy_aliases.add(as_name)
                elif alias.name == "sys":
                    sys_aliases.add(as_name)
                elif alias.name == "builtins":
                    builtins_aliases.add(as_name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                as_name = alias.asname or alias.name
                if node.module == "importlib" and alias.name == "import_module":
                    import_module_aliases.add(as_name)
                elif node.module == "importlib" and alias.name == "util":
                    importlib_util_aliases.add(as_name)
                elif node.module == "importlib.util" and alias.name == "spec_from_file_location":
                    importlib_util_aliases.add(as_name)
                elif node.module == "builtins" and alias.name == "__import__":
                    dunder_import_aliases.add(as_name)
                elif node.module == "runpy" and alias.name in ("run_module", "run_path"):
                    runpy_aliases.add(as_name)

    # Collect simple top-level constant string bindings (handles simple alias obfuscation).
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            val = _const_str(node.value, str_consts)
            if val is not None:
                str_consts[node.targets[0].id] = val
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            val = _const_str(node.value, str_consts)
            if val is not None:
                str_consts[node.target.id] = val

    def _is_attr_of(expr: ast.AST, roots: set[str], attr: str) -> bool:
        if isinstance(expr, ast.Attribute) and expr.attr == attr:
            if isinstance(expr.value, ast.Name) and expr.value.id in roots:
                return True
            if isinstance(expr.value, ast.Attribute) and isinstance(expr.value.value, ast.Name):
                if expr.value.value.id in importlib_aliases and expr.value.attr == "util" and attr == "spec_from_file_location":
                    return True
        return False

    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", 1)
        if isinstance(node, ast.Import):
            for alias in node.names:
                hit = _matches_module(alias.name, forbidden_mods)
                if hit:
                    errs.append(f"{rel}:{lineno}: AST forbidden import {alias.name!r} (matches {hit!r})")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod:
                hit = _matches_module(mod, forbidden_mods)
                if hit:
                    errs.append(f"{rel}:{lineno}: AST forbidden from-import {mod!r} (matches {hit!r})")
            for alias in node.names:
                full = f"{mod}.{alias.name}" if mod else alias.name
                hit = _matches_module(full, forbidden_mods) or _matches_module(alias.name, forbidden_mods)
                if hit:
                    errs.append(f"{rel}:{lineno}: AST forbidden import target {full!r} (matches {hit!r})")
        elif isinstance(node, ast.Subscript):
            if _is_attr_of(node.value, sys_aliases, "modules"):
                key = _const_str(node.slice, str_consts)
                if key is not None:
                    hit = _matches_module(key, forbidden_mods)
                    if hit:
                        errs.append(f"{rel}:{lineno}: AST sys.modules access targeting forbidden {key!r} (matches {hit!r})")
                elif not allow_dynamic:
                    errs.append(f"{rel}:{lineno}: AST dynamic sys.modules[...] lookup blocked (set allow_dynamic_imports=true to override)")
        elif isinstance(node, ast.Call):
            fn = node.func
            first_arg = _const_str(node.args[0], str_consts) if node.args else None
            # Direct/aliased __import__, importlib.import_module
            is_dunder = (
                (isinstance(fn, ast.Name) and fn.id in dunder_import_aliases)
                or _is_attr_of(fn, builtins_aliases, "__import__")
            )
            is_import_mod = (
                (isinstance(fn, ast.Name) and fn.id in import_module_aliases)
                or _is_attr_of(fn, importlib_aliases, "import_module")
            )
            is_spec = (
                (isinstance(fn, ast.Name) and fn.id in importlib_util_aliases)
                or _is_attr_of(fn, importlib_util_aliases, "spec_from_file_location")
            )
            is_runpy = (
                (isinstance(fn, ast.Name) and fn.id in runpy_aliases)
                or _is_attr_of(fn, runpy_aliases, "run_module")
                or _is_attr_of(fn, runpy_aliases, "run_path")
            )
            if is_dunder or is_import_mod:
                if first_arg is not None:
                    hit = _matches_module(first_arg, forbidden_mods)
                    if hit:
                        errs.append(f"{rel}:{lineno}: AST dynamic import of forbidden {first_arg!r} (matches {hit!r})")
                elif not allow_dynamic:
                    errs.append(f"{rel}:{lineno}: AST dynamic import with non-literal argument blocked (bypass risk)")
            elif is_spec:
                path_arg = _const_str(node.args[1], str_consts) if len(node.args) >= 2 else first_arg
                if path_arg is not None:
                    hit = _matches_path_like(path_arg, forbidden_mods, old_paths)
                    if hit:
                        errs.append(f"{rel}:{lineno}: AST spec_from_file_location targets forbidden {path_arg!r} (matches {hit!r})")
                elif not allow_dynamic:
                    errs.append(f"{rel}:{lineno}: AST spec_from_file_location with non-literal path blocked (bypass risk)")
            elif is_runpy:
                if first_arg is not None:
                    hit = _matches_path_like(first_arg, forbidden_mods, old_paths)
                    if hit:
                        errs.append(f"{rel}:{lineno}: AST runpy targets forbidden {first_arg!r} (matches {hit!r})")
                elif not allow_dynamic:
                    errs.append(f"{rel}:{lineno}: AST runpy with non-literal target blocked (bypass risk)")
            elif isinstance(fn, ast.Name) and fn.id in ("exec", "eval") and not allow_dynamic:
                errs.append(f"{rel}:{lineno}: AST {fn.id}() blocked as potential firewall bypass")
            elif isinstance(fn, ast.Name) and fn.id == "getattr" and len(node.args) >= 2:
                attr_name = _const_str(node.args[1], str_consts)
                if attr_name in ("__import__", "import_module", "spec_from_file_location", "run_module", "run_path"):
                    if not allow_dynamic:
                        errs.append(f"{rel}:{lineno}: AST getattr(..., {attr_name!r}) dynamic import lookup blocked")
    return errs


def check_firewall(root: Path, cfg: dict[str, Any], allow_empty: bool = False) -> tuple[bool, list[str]]:
    errors: list[str] = []
    core = cfg["core"]
    old_paths = core["old_paths"]
    new_paths = core["new_paths"]
    overlap = is_overlap(root, old_paths, new_paths)
    if overlap:
        errors.append(f"old/new paths overlap: {overlap}")
    patterns = list(core.get("forbidden_patterns") or [])
    if "forbidden_modules" in core:
        forbidden_mods = list(core.get("forbidden_modules") or [])
    else:
        forbidden_mods = _derive_module_names(root, old_paths, new_paths)
    allow_dynamic = bool(core.get("allow_dynamic_imports", False))

    if not patterns and not forbidden_mods and not allow_empty:
        return False, ["both core.forbidden_patterns and core.forbidden_modules are empty; configure rules to block old-core imports"]
    files = expand_paths(root, new_paths)
    if not files:
        return False, ["no files found under core.new_paths"]

    compiled = []
    for pat in patterns:
        compiled.append((pat, re.compile(pat[3:]) if pat.startswith("re:") else None))

    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() == ".py" and forbidden_mods:
            errors.extend(_ast_firewall_errors(rel, text, forbidden_mods, old_paths, allow_dynamic))
        for lineno, line in enumerate(text.splitlines(), 1):
            for raw, rx in compiled:
                if rx.search(line) if rx else raw in line:
                    errors.append(f"{rel}:{lineno}: matched forbidden pattern {raw!r}: {line.strip()[:120]}")
    return (not errors), errors


def cmd_firewall(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    ok, errors = check_firewall(root, cfg, allow_empty=args.allow_empty)
    if not ok:
        print("FIREWALL FAIL:")
        for e in errors:
            print(f"  - {e}")
        print(f"  note: {FIREWALL_CAVEAT}")
        return 1
    core = cfg["core"]
    n_files = len(expand_paths(root, core["new_paths"]))
    n_pats = len(core.get("forbidden_patterns") or [])
    n_mods = len(core.get("forbidden_modules") if "forbidden_modules" in core else _derive_module_names(root, core["old_paths"], core["new_paths"]))
    print(f"FIREWALL PASS: {n_files} file(s) clean ({n_mods} AST module rule(s), {n_pats} pattern(s))")
    print(f"  note: {FIREWALL_CAVEAT}")
    return 0


def _git_base_manifest(root: Path, base_ref: str = "HEAD") -> dict[str, Any]:
    cp_rev = _subproc(["git", "rev-parse", base_ref], root, timeout=15)
    if cp_rev.returncode != 0:
        raise RuntimeError(f"git rev-parse {base_ref} failed: {cp_rev.stderr.strip()}")
    base_commit = cp_rev.stdout.strip()
    cp_tree = subprocess.run(
        ["git", "ls-tree", "-r", "-z", base_commit],
        cwd=str(root),
        shell=False,
        capture_output=True,
        timeout=30,
    )
    if cp_tree.returncode != 0:
        raise RuntimeError(f"git ls-tree failed: {cp_tree.stderr.decode('utf-8', 'replace').strip()}")
    entries: list[tuple[str, str]] = []
    for raw in cp_tree.stdout.split(b"\x00"):
        if not raw:
            continue
        meta_b, path_b = raw.split(b"\t", 1)
        parts = meta_b.decode("ascii").split()
        if len(parts) == 3 and parts[1] == "blob":
            entries.append((path_b.decode("utf-8", "surrogateescape"), parts[2]))

    base_files: dict[str, str] = {}
    if entries:
        batch_in = ("\n".join(oid for _, oid in entries) + "\n").encode("ascii")
        proc = subprocess.run(
            ["git", "cat-file", "--batch"],
            cwd=str(root),
            shell=False,
            input=batch_in,
            capture_output=True,
            timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"git cat-file failed: {proc.stderr.decode('utf-8', 'replace').strip()}")
        buf = proc.stdout
        pos = 0
        for rel_path, _oid in entries:
            nl = buf.index(b"\n", pos)
            header = buf[pos:nl].decode("ascii").split()
            size = int(header[2])
            start = nl + 1
            data = buf[start:start + size]
            pos = start + size + 1
            base_files[rel_path] = sha256_bytes(data)

    base_files = dict(sorted(base_files.items()))
    return {
        "base_ref": base_ref,
        "base_commit": base_commit,
        "base_manifest_sha256": sha256_bytes(canonical_json(base_files)),
        "base_files": base_files,
        "created_at": now_iso(),
    }


def _blast_radius_against_manifest(
    root: Path,
    manifest: dict[str, Any],
    allowed: list[str],
) -> tuple[bool, list[str], list[str], str]:
    base_files = manifest["base_files"]
    expected_digest = sha256_bytes(canonical_json(base_files))
    if manifest.get("base_manifest_sha256") != expected_digest:
        return False, [], ["blast-radius snapshot base_manifest_sha256 mismatch (snapshot tampered)"], "snapshot"
    proof_path = root / DRE_DIR / "proof.json"
    if proof_path.is_file():
        proof = read_json(proof_path)
        p_br = proof.get("blast_radius")
        if p_br and p_br.get("base_manifest_sha256") and p_br["base_manifest_sha256"] != expected_digest:
            return False, [], ["blast-radius snapshot does not match proof.json base_manifest_sha256"], "snapshot"

    cur_files: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        parts = p.relative_to(root).parts
        if any(part in SKIP_DIRS for part in parts) or rel.startswith(f"{DRE_DIR}/"):
            continue
        if p.name.endswith(".pyc") or rel in PACKET_EXCLUDED_FILES:
            continue
        cur_files[rel] = sha256_file(p)

    changed = sorted(
        k for k in set(base_files) | set(cur_files)
        if not k.startswith(f"{DRE_DIR}/") and base_files.get(k) != cur_files.get(k)
    )
    violations = [
        rel for rel in changed
        if not any(rel == a or rel.startswith(a + "/") for a in allowed)
    ]
    return (not violations), changed, violations, "snapshot"


def evaluate_blast_radius(root: Path, cfg: dict[str, Any], base: str = "HEAD") -> tuple[bool, list[str], list[str], str]:
    allowed = [p.rstrip("/") for p in (cfg["core"].get("allowed_paths") or [])]
    if not allowed:
        raise ValueError("core.allowed_paths is empty")
    if (root / ".git").exists():
        cp = _subproc(["git", "diff", "--name-only", base], root, timeout=15)
        if cp.returncode != 0:
            raise RuntimeError(f"git diff failed: {cp.stderr.strip()}")
        changed = [line.strip() for line in cp.stdout.splitlines() if line.strip()]
        untracked = _subproc(["git", "ls-files", "--others", "--exclude-standard"], root, timeout=15)
        if untracked.returncode == 0:
            changed.extend(line.strip() for line in untracked.stdout.splitlines() if line.strip())
        changed = sorted({c for c in changed if not c.startswith(f"{DRE_DIR}/")})
        violations = [
            rel for rel in changed
            if not any(rel == a or rel.startswith(a + "/") for a in allowed)
        ]
        return (not violations), changed, violations, "git"

    snap_path = root / DRE_DIR / "blast-radius-snapshot.json"
    if snap_path.is_file():
        manifest = read_json(snap_path)
        if base and manifest.get("base_ref") and base != manifest["base_ref"]:
            raise RuntimeError(
                f"no .git directory; snapshot covers base_ref={manifest['base_ref']!r}, cannot diff against {base!r}"
            )
        return _blast_radius_against_manifest(root, manifest, allowed)
    raise RuntimeError("no .git directory and no .dre/blast-radius-snapshot.json found")


def cmd_blast_radius(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    try:
        ok, changed, violations, source = evaluate_blast_radius(root, cfg, base=args.base)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    allowed = [p.rstrip("/") for p in (cfg["core"].get("allowed_paths") or [])]
    if not ok:
        print(f"BLAST-RADIUS FAIL ({source}): edits leaked outside allowed_paths:")
        for v in violations:
            print(f"  - {v}")
        return 1
    print(f"BLAST-RADIUS PASS ({source}): {len(changed)} changed file(s) within {allowed}")
    return 0


def audit_commands(root: Path) -> list[dict[str, Any]]:
    dre_dir = root / DRE_DIR
    findings: list[dict[str, Any]] = []

    def _inspect(file_name: str, key: str, entry: dict[str, Any], cmd_key: str = "cmd") -> None:
        if entry.get("configured") is False:
            findings.append({
                "source": f"{file_name}:{key}",
                "severity": "info",
                "issue": "starter template has configured=false (must configure before running)",
                "command": format_cmd(entry.get(cmd_key, "")),
                "shell": bool(entry.get("shell", False)),
            })
            return
        cmd = entry.get(cmd_key)
        entry_shell = bool(entry.get("shell", False))
        rendered = format_cmd(cmd) if cmd is not None else ""
        if isinstance(cmd, str):
            findings.append({
                "source": f"{file_name}:{key}",
                "severity": "high",
                "issue": "string command (shell execution risk; prefer argv list)" if entry_shell else "string command without shell=true (blocked by default)",
                "command": rendered,
                "shell": entry_shell,
            })
            if SHELL_META_RE.search(cmd):
                findings.append({
                    "source": f"{file_name}:{key}",
                    "severity": "high",
                    "issue": "contains shell metacharacters (pipes, chaining, redirection, or command substitution)",
                    "command": rendered,
                    "shell": entry_shell,
                })
        elif entry_shell:
            findings.append({
                "source": f"{file_name}:{key}",
                "severity": "high",
                "issue": "entry sets shell=true",
                "command": rendered,
                "shell": True,
            })
        elif not isinstance(cmd, list) or not cmd:
            findings.append({
                "source": f"{file_name}:{key}",
                "severity": "high",
                "issue": "missing or invalid command (expected non-empty argv list)",
                "command": rendered,
                "shell": False,
            })
        for label, rx in SUSPICIOUS_CMD_RULES:
            if rx.search(rendered):
                findings.append({
                    "source": f"{file_name}:{key}",
                    "severity": "high",
                    "issue": f"suspicious pattern: {label}",
                    "command": rendered,
                    "shell": entry_shell,
                })
        if isinstance(cmd, list):
            for tok in cmd:
                s = str(tok)
                if ".." in Path(s).parts and not s.startswith("--"):
                    findings.append({
                        "source": f"{file_name}:{key}",
                        "severity": "medium",
                        "issue": f"argument traverses parent directory: {s!r}",
                        "command": rendered,
                        "shell": entry_shell,
                    })

    cmds_path = dre_dir / "commands.json"
    if cmds_path.is_file():
        for name, entry in read_json(cmds_path).items():
            if isinstance(entry, dict):
                _inspect("commands.json", name, entry, cmd_key="cmd")
    for plan_name in ("benchmark.json", "structure.json"):
        p = dre_dir / plan_name
        if p.is_file():
            entry = read_json(p)
            if isinstance(entry, dict):
                _inspect(plan_name, "command", entry, cmd_key="command")
    ext_path = dre_dir / "extension.json"
    if ext_path.is_file():
        ext = read_json(ext_path)
        if isinstance(ext, dict) and ext.get("configured") is False:
            findings.append({
                "source": "extension.json",
                "severity": "info",
                "issue": "starter template has configured=false (must configure before proof)",
                "command": "",
                "shell": False,
            })
    return findings


def cmd_audit_commands(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    findings = audit_commands(root)
    high = [f for f in findings if f["severity"] in ("high", "medium")]
    if args.json:
        print(json.dumps({"findings": findings, "high_or_medium": len(high)}, indent=2))
    else:
        if not findings:
            print("AUDIT-COMMANDS PASS: all configured commands use clean argv lists with no flagged patterns")
        else:
            print(f"AUDIT-COMMANDS: {len(findings)} finding(s) ({len(high)} medium/high)")
            for f in findings:
                print(f"  - [{f['severity'].upper()}] {f['source']}: {f['issue']}  ({f['command'][:120]})")
    if args.strict and high:
        return 1
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    commands = read_json(root / DRE_DIR / "commands.json")
    entry = commands.get(args.name)
    if not entry or "cmd" not in entry:
        print(f"error: command {args.name!r} not configured in .dre/commands.json", file=sys.stderr)
        return 2
    if entry.get("configured") is False:
        print(f"error: command {args.name!r} is still an unconfigured starter template (configured: false)", file=sys.stderr)
        return 2
    timeout = int(entry.get("timeout", 300))
    t0 = time.monotonic()
    try:
        cp, shell_used = run_cmd(
            entry["cmd"],
            root,
            timeout=timeout,
            allow_shell=args.allow_shell,
            entry_shell=bool(entry.get("shell", False)),
        )
    except CommandSafetyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    elapsed = round(time.monotonic() - t0, 3)
    log_path = root / DRE_DIR / "evidence" / f"{args.name}-{ts_compact()}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_text = (
        f"$ {format_cmd(entry['cmd'])}\n"
        f"shell={shell_used}  exit={cp.returncode}  elapsed_s={elapsed}\n"
        f"--- stdout ---\n{cp.stdout}\n"
        f"--- stderr ---\n{cp.stderr}\n"
    )
    log_path.write_text(log_text, encoding="utf-8")
    results_path = root / DRE_DIR / "results.json"
    results = read_json(results_path) if results_path.is_file() else {}
    results[args.name] = {
        "passed": cp.returncode == 0,
        "exit_code": cp.returncode,
        "elapsed_s": elapsed,
        "shell_used": shell_used,
        "log": log_path.relative_to(root).as_posix(),
        "log_sha256": sha256_file(log_path),
        "timestamp": now_iso(),
    }
    write_json(results_path, results)
    tag = "PASS" if cp.returncode == 0 else "FAIL"
    print(f"RUN {args.name}: {tag} (exit={cp.returncode}, shell={shell_used}, {elapsed}s) -> {results[args.name]['log']}")
    return 0 if cp.returncode == 0 else 1


def _percentile(sorted_vals: list[float], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _extract_stdout_section(log_text: str) -> str:
    if "--- stdout ---\n" in log_text:
        after = log_text.split("--- stdout ---\n", 1)[1]
        if "\n--- stderr ---" in after:
            return after.split("\n--- stderr ---", 1)[0]
        return after
    return log_text


def _validate_negative_control_result(root: Path, results: dict[str, Any]) -> tuple[bool, dict[str, Any] | None, str | None]:
    rec = results.get("negative_control")
    if not rec:
        return False, None, "negative_control has not been executed (run 'dre.py run negative_control')"
    if not rec.get("passed") or rec.get("exit_code") != 0:
        return False, None, f"negative_control command did not pass (exit_code={rec.get('exit_code')})"
    log_rel = rec.get("log")
    if not log_rel:
        return False, None, "negative_control result missing log path"
    lp = root / log_rel
    if not lp.is_file():
        return False, None, f"negative_control log missing: {log_rel}"
    if sha256_file(lp) != rec.get("log_sha256"):
        return False, None, f"negative_control log SHA256 mismatch: {log_rel}"
    stdout_text = _extract_stdout_section(lp.read_text(encoding="utf-8"))
    try:
        payload = parse_last_json(stdout_text)
    except (json.JSONDecodeError, ValueError):
        return False, None, (
            "negative_control log must end with a JSON object proving the oracle was invoked and failed "
            "(required keys: mutation_detected=true, baseline_exit_code=0, mutated_exit_code!=0, oracle_command)"
        )
    if payload.get("mutation_detected") is not True:
        return False, None, "negative_control JSON does not confirm mutation_detected=true"
    base_rc = payload.get("baseline_exit_code")
    mut_rc = payload.get("mutated_exit_code")
    if type(base_rc) is not int or base_rc != 0:
        return False, None, f"negative_control baseline_exit_code must be 0, got {base_rc!r}"
    if type(mut_rc) is not int or mut_rc == 0:
        return False, None, f"negative_control mutated_exit_code must be non-zero, got {mut_rc!r}"
    ocmd = payload.get("oracle_command")
    if not ocmd or not isinstance(ocmd, (list, str)):
        return False, None, "negative_control JSON missing oracle_command"
    summary = {
        "mutation_detected": True,
        "baseline_exit_code": base_rc,
        "mutated_exit_code": mut_rc,
        "oracle_command": ocmd,
        "failing_cases": payload.get("failing_cases", []),
        "summary": payload.get("summary", ""),
        "log": log_rel,
        "log_sha256": rec["log_sha256"],
    }
    return True, summary, None


def run_benchmark(root: Path, *, allow_shell: bool = False) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "benchmark.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        raise RuntimeError("benchmark.json is still an unconfigured starter template (configured: false)")
    cmd_tpl = plan["command"]
    entry_shell = bool(plan.get("shell", False))
    variants = plan["variants"]
    samples = int(plan.get("samples", 9))
    warmups = int(plan.get("warmups", 1))
    timeout = int(plan.get("timeout", 180))
    seed = int(plan.get("seed", 42))
    resamples = int(plan.get("resamples", 2000))
    min_imp = float(plan.get("min_improvement", 0.10))
    max_reg = float(plan.get("max_regression", 0.05))
    min_primary = int(plan.get("min_improved_primary", 1))
    metrics_spec = plan["metrics"]
    shell_used_any = False

    def _exec(variant: str) -> dict[str, float]:
        nonlocal shell_used_any
        val = variants[variant]
        cmd = (
            [str(x).replace("{variant}", str(val)) for x in cmd_tpl]
            if isinstance(cmd_tpl, list)
            else str(cmd_tpl).replace("{variant}", str(val))
        )
        cp, used_sh = run_cmd(cmd, root, timeout=timeout, allow_shell=allow_shell, entry_shell=entry_shell)
        shell_used_any = shell_used_any or used_sh
        if cp.returncode != 0:
            raise RuntimeError(f"benchmark failed for {variant} (exit={cp.returncode}): {cp.stderr.strip()}")
        parsed = parse_last_json(cp.stdout)
        return {k: float(parsed[k]) for k in metrics_spec}

    for _ in range(warmups):
        _exec("old")
        _exec("new")

    rng = random.Random(seed)
    raw: dict[str, list[dict[str, float]]] = {"old": [], "new": []}
    for _ in range(samples):
        order = ["old", "new"] if rng.random() < 0.5 else ["new", "old"]
        for v in order:
            raw[v].append(_exec(v))

    brng = random.Random(seed + 1)
    metric_results: dict[str, Any] = {}
    faster_primaries = 0
    any_worse = False
    for name, spec in metrics_spec.items():
        direction = spec.get("direction", "lower")
        primary = bool(spec.get("primary", False))
        old_vals = [r[name] for r in raw["old"]]
        new_vals = [r[name] for r in raw["new"]]
        med_old = statistics.median(old_vals)
        med_new = statistics.median(new_vals)
        if med_old <= 0 or med_new <= 0:
            ratio = float("inf")
            ci_lo, ci_hi = float("inf"), float("inf")
        else:
            ratio = (med_new / med_old) if direction == "lower" else (med_old / med_new)
            boot = []
            n_o, n_n = len(old_vals), len(new_vals)
            for _ in range(resamples):
                bo = statistics.median(old_vals[brng.randrange(n_o)] for _ in range(n_o))
                bn = statistics.median(new_vals[brng.randrange(n_n)] for _ in range(n_n))
                if bo > 0 and bn > 0:
                    boot.append((bn / bo) if direction == "lower" else (bo / bn))
            boot.sort()
            ci_lo = _percentile(boot, 0.025)
            ci_hi = _percentile(boot, 0.975)

        if ratio > 1.0 + max_reg:
            cls = "worse"
            any_worse = True
        elif ratio <= 1.0 - min_imp and ci_hi < 1.0:
            cls = "faster"
            if primary:
                faster_primaries += 1
        else:
            cls = "inconclusive"
        metric_results[name] = {
            "direction": direction,
            "primary": primary,
            "median_old": med_old,
            "median_new": med_new,
            "ratio_better_below_1": ratio,
            "ci95_low": ci_lo,
            "ci95_high": ci_hi,
            "classification": cls,
            "samples_old": old_vals,
            "samples_new": new_vals,
        }

    passed = (not any_worse) and (faster_primaries >= min_primary)
    res = {
        "passed": passed,
        "verdict": "faster" if passed else "not_proven",
        "shell_used": shell_used_any,
        "samples": samples,
        "warmups": warmups,
        "seed": seed,
        "resamples": resamples,
        "plan_sha256": sha256_file(plan_path),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "timestamp": now_iso(),
        "metrics": metric_results,
    }
    write_json(root / DRE_DIR / "benchmark-result.json", res)
    return passed, res


def cmd_bench(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    try:
        passed, res = run_benchmark(root, allow_shell=args.allow_shell)
    except (CommandSafetyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for name, m in res["metrics"].items():
        print(f"  {name}: {m['median_old']:.4f} -> {m['median_new']:.4f}  R={m['ratio_better_below_1']:.3f}  CI95=[{m['ci95_low']:.3f}, {m['ci95_high']:.3f}]  {m['classification']}")
    print(f"BENCH {'PASS' if passed else 'FAIL'}: verdict={res['verdict']}")
    return 0 if passed else 1


def run_structure(root: Path, *, allow_shell: bool = False) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "structure.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        raise RuntimeError("structure.json is still an unconfigured starter template (configured: false)")
    cmd_tpl = plan["command"]
    entry_shell = bool(plan.get("shell", False))
    variants = plan["variants"]
    timeout = int(plan.get("timeout", 180))
    min_imp = float(plan.get("min_improvement", 0.05))
    max_reg = float(plan.get("max_regression", 0.05))
    min_primary = int(plan.get("min_improved_primary", 2))
    metrics_spec = plan["metrics"]
    shell_used_any = False

    vals = {}
    for v in ("old", "new"):
        val = variants[v]
        cmd = (
            [str(x).replace("{variant}", str(val)) for x in cmd_tpl]
            if isinstance(cmd_tpl, list)
            else str(cmd_tpl).replace("{variant}", str(val))
        )
        cp, used_sh = run_cmd(cmd, root, timeout=timeout, allow_shell=allow_shell, entry_shell=entry_shell)
        shell_used_any = shell_used_any or used_sh
        if cp.returncode != 0:
            raise RuntimeError(f"structure failed for {v}: {cp.stderr.strip()}")
        vals[v] = parse_last_json(cp.stdout)

    metric_results = {}
    improved_primaries = 0
    any_worse = False
    for name, spec in metrics_spec.items():
        direction = spec.get("direction", "lower")
        primary = bool(spec.get("primary", False))
        old_v = float(vals["old"][name])
        new_v = float(vals["new"][name])
        ratio = (new_v / old_v) if (direction == "lower" and old_v > 0) else ((old_v / new_v) if new_v > 0 else float("inf"))
        if ratio > 1.0 + max_reg:
            cls = "worse"
            any_worse = True
        elif ratio <= 1.0 - min_imp:
            cls = "improved"
            if primary:
                improved_primaries += 1
        else:
            cls = "unchanged"
        metric_results[name] = {
            "direction": direction,
            "primary": primary,
            "old": old_v,
            "new": new_v,
            "ratio_better_below_1": ratio,
            "classification": cls,
        }
    passed = (not any_worse) and (improved_primaries >= min_primary)
    res = {
        "passed": passed,
        "shell_used": shell_used_any,
        "plan_sha256": sha256_file(plan_path),
        "timestamp": now_iso(),
        "metrics": metric_results,
    }
    write_json(root / DRE_DIR / "structure-result.json", res)
    return passed, res


def cmd_structure(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    try:
        passed, res = run_structure(root, allow_shell=args.allow_shell)
    except (CommandSafetyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for name, m in res["metrics"].items():
        print(f"  {name}: {m['old']:.0f} -> {m['new']:.0f}  R={m['ratio_better_below_1']:.3f}  {m['classification']}")
    print(f"STRUCTURE {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


def _burden(cost: dict[str, Any]) -> float:
    return (
        4.0 * float(cost["modules_touched"])
        + 3.0 * float(cost["core_files_touched"])
        + 2.0 * float(cost["public_changes"])
        + float(cost["files_touched"])
        + float(cost["loc_changed"]) / 100.0
    )


def eval_extension(root: Path, cfg: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "extension.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        return False, {"passed": False, "min_drills": int(plan.get("min_drills", 1)), "blockers": ["extension.json is still an unconfigured starter template"], "drills": []}
    min_drills = int(plan.get("min_drills", 1))
    drills = plan.get("drills") or []
    verifier = cfg["owners"]["verifier"]
    blockers: list[str] = []
    evaluated = []
    if len(drills) < min_drills:
        blockers.append(f"need >= {min_drills} extension drill(s), got {len(drills)}")
    for d in drills:
        did = d.get("id", "unknown")
        old_c, new_c = d["old"], d["new"]
        d_errs = []
        strictly_lower = False
        for field in COST_FIELDS:
            ov, nv = float(old_c[field]), float(new_c[field])
            if ov < 0 or nv < 0:
                d_errs.append(f"{did}: negative {field}")
            if nv > ov:
                d_errs.append(f"{did}: {field} increased ({ov} -> {nv})")
            elif nv < ov:
                strictly_lower = True
        if not strictly_lower:
            d_errs.append(f"{did}: no cost field strictly decreased")
        if d.get("verified_by") != verifier:
            d_errs.append(f"{did}: verified_by={d.get('verified_by')!r} != owners.verifier={verifier!r}")
        ev = d.get("evidence", "")
        ev_path = root / ev if ev else None
        if not ev or not ev_path or not ev_path.is_file() or ev_path.stat().st_size == 0:
            d_errs.append(f"{did}: missing or empty evidence file {ev!r}")
        blockers.extend(d_errs)
        evaluated.append({
            "id": did,
            "feature": d.get("feature", ""),
            "old": old_c,
            "new": new_c,
            "burden_old": round(_burden(old_c), 2),
            "burden_new": round(_burden(new_c), 2),
            "evidence": ev,
            "passed": not d_errs,
        })
    passed = not blockers
    res = {
        "passed": passed,
        "min_drills": min_drills,
        "blockers": blockers,
        "plan_sha256": sha256_file(plan_path),
        "timestamp": now_iso(),
        "drills": evaluated,
    }
    write_json(root / DRE_DIR / "extension-result.json", res)
    return passed, res


def cmd_extension(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    passed, res = eval_extension(root, cfg)
    for d in res["drills"]:
        print(f"  {d['id']}: burden {d['burden_old']} -> {d['burden_new']}  {'PASS' if d['passed'] else 'FAIL'}")
    for b in res["blockers"]:
        print(f"  blocker: {b}")
    print(f"EXTENSION {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


def _collect_evidence(root: Path) -> list[dict[str, Any]]:
    dre_dir = root / DRE_DIR
    candidates: list[Path] = []
    for name in (
        "ledger.jsonl", "archive.json", "commands.json", "results.json",
        "conformance.json", "benchmark.json", "benchmark-result.json",
        "structure.json", "structure-result.json", "extension.json", "extension-result.json",
    ):
        p = dre_dir / name
        if p.is_file():
            candidates.append(p)
    snap = dre_dir / "evidence" / "config-at-proof.json"
    if snap.is_file():
        candidates.append(snap)
    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    for info in results.values():
        if info.get("log"):
            lp = root / info["log"]
            if lp.is_file():
                candidates.append(lp)
    if (dre_dir / "archive.json").is_file():
        arch = read_json(dre_dir / "archive.json")
        if arch.get("archive_path"):
            ap = root / arch["archive_path"]
            if ap.is_file():
                candidates.append(ap)
    if (dre_dir / "extension.json").is_file():
        ext = read_json(dre_dir / "extension.json")
        for d in ext.get("drills") or []:
            if d.get("evidence"):
                ep = root / d["evidence"]
                if ep.is_file():
                    candidates.append(ep)
    unique = sorted({p.resolve() for p in candidates})
    return [
        {"path": p.relative_to(root).as_posix(), "sha256": sha256_file(p), "bytes": p.stat().st_size}
        for p in unique
    ]


def compute_bundle_sha(proof: dict[str, Any]) -> str:
    payload = {k: v for k, v in proof.items() if k != "bundle_sha256"}
    return sha256_bytes(canonical_json(payload))


def cmd_proof(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    dre_dir = root / DRE_DIR
    cfg = load_config(root)
    blockers: list[str] = []

    if not args.no_rerun:
        if (dre_dir / "benchmark.json").is_file():
            try:
                b_ok, b_res = run_benchmark(root, allow_shell=args.allow_shell)
            except (CommandSafetyError, RuntimeError) as exc:
                b_ok, b_res = False, {"passed": False, "metrics": {}, "error": str(exc)}
                blockers.append(f"benchmark error: {exc}")
        else:
            b_ok, b_res = False, {"passed": False, "metrics": {}}
        if (dre_dir / "structure.json").is_file():
            try:
                s_ok, s_res = run_structure(root, allow_shell=args.allow_shell)
            except (CommandSafetyError, RuntimeError) as exc:
                s_ok, s_res = False, {"passed": False, "metrics": {}, "error": str(exc)}
                blockers.append(f"structure error: {exc}")
        else:
            s_ok, s_res = False, {"passed": False, "metrics": {}}
    else:
        b_res = read_json(dre_dir / "benchmark-result.json") if (dre_dir / "benchmark-result.json").is_file() else {"passed": False, "metrics": {}}
        b_ok = bool(b_res.get("passed"))
        s_res = read_json(dre_dir / "structure-result.json") if (dre_dir / "structure-result.json").is_file() else {"passed": False, "metrics": {}}
        s_ok = bool(s_res.get("passed"))

    if (dre_dir / "extension.json").is_file():
        e_ok, e_res = eval_extension(root, cfg)
    else:
        e_ok, e_res = False, {"passed": False, "blockers": ["missing extension.json"], "drills": []}

    fw_ok, fw_errs = check_firewall(root, cfg)
    if not fw_ok:
        blockers.extend([f"firewall: {e}" for e in fw_errs[:5]])

    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    for req in ("baseline_old", "baseline_new", "differential"):
        rec = results.get(req) or {}
        if not rec.get("passed"):
            blockers.append(f"command {req!r} has not passed")
        else:
            lp = root / rec.get("log", "")
            if not rec.get("log") or not lp.is_file() or sha256_file(lp) != rec.get("log_sha256"):
                blockers.append(f"command {req!r} log missing or SHA256 mismatch")

    neg_ok, neg_summary, neg_err = _validate_negative_control_result(root, results)
    if not neg_ok:
        blockers.append(f"negative_control: {neg_err}")

    if not (dre_dir / "archive.json").is_file():
        blockers.append("missing archive.json (run 'dre.py archive')")
    else:
        arch = read_json(dre_dir / "archive.json")
        ap = root / arch.get("archive_path", "")
        if not ap.is_file() or sha256_file(ap) != arch.get("sha256"):
            blockers.append("archive tar missing or SHA256 mismatch")

    conf = read_json(dre_dir / "conformance.json") if (dre_dir / "conformance.json").is_file() else {}
    if not conf.get("discrepancies_triaged") or int(conf.get("unexplained_discrepancies", 1)) != 0:
        blockers.append("conformance not triaged or unexplained_discrepancies != 0")

    ledger = read_jsonl(dre_dir / "ledger.jsonl")
    open_k = [r.get("id") for r in ledger if r.get("status") == "open"]
    if open_k:
        blockers.append(f"open ledger items: {open_k}")

    br_record: dict[str, Any] | None = None
    if (root / ".git").exists():
        base_ref = cfg.get("blast_radius_base", "HEAD")
        try:
            manifest = _git_base_manifest(root, base_ref)
            br_ok, br_changed, br_violations, br_src = evaluate_blast_radius(root, cfg, base=base_ref)
            br_record = {
                "source": br_src,
                "base_ref": manifest["base_ref"],
                "base_commit": manifest["base_commit"],
                "base_manifest_sha256": manifest["base_manifest_sha256"],
                "changed_files": br_changed,
                "violations": br_violations,
                "passed": br_ok,
            }
            if cfg.get("mode") == "partial" and not br_ok:
                blockers.append(f"blast_radius: leaked outside allowed_paths: {br_violations}")
        except (ValueError, RuntimeError) as exc:
            if cfg.get("mode") == "partial":
                blockers.append(f"blast_radius: {exc}")

    if not b_ok:
        blockers.append("speed benchmark did not pass")
    if not s_ok:
        blockers.append("cleanliness structure check did not pass")
    if not e_ok:
        blockers.extend([f"extension: {x}" for x in e_res.get("blockers", ["failed"])])

    shell_commands = sorted(
        name for name, rec in results.items() if isinstance(rec, dict) and rec.get("shell_used")
    )
    if b_res.get("shell_used"):
        shell_commands.append("benchmark")
    if s_res.get("shell_used"):
        shell_commands.append("structure")

    write_json(dre_dir / "evidence" / "config-at-proof.json", cfg)
    evidence = _collect_evidence(root)
    verdict = "strictly_better" if not blockers else "not_yet"
    proof: dict[str, Any] = {
        "created_at": now_iso(),
        "name": cfg["name"],
        "mode": cfg["mode"],
        "tier": cfg["tier"],
        "verdict": verdict,
        "blockers": blockers,
        "behavior": {
            "baseline_old": bool(results.get("baseline_old", {}).get("passed")),
            "baseline_new": bool(results.get("baseline_new", {}).get("passed")),
            "differential": bool(results.get("differential", {}).get("passed")),
            "negative_control": neg_summary,
            "firewall_clean": fw_ok,
        },
        "knowledge": {
            "total": len(ledger),
            "open": len(open_k),
        },
        "command_safety": {
            "shell_used_commands": shell_commands,
            "audit_high_or_medium": sum(1 for f in audit_commands(root) if f["severity"] in ("high", "medium")),
        },
        "speed": {"passed": b_ok, "metrics": b_res.get("metrics", {})},
        "cleanliness": {"passed": s_ok, "metrics": s_res.get("metrics", {})},
        "extensibility": {"passed": e_ok, "drills": e_res.get("drills", [])},
        "evidence": evidence,
    }
    if br_record is not None:
        proof["blast_radius"] = br_record
    proof["bundle_sha256"] = compute_bundle_sha(proof)
    write_json(dre_dir / "proof.json", proof)
    print(f"PROOF {verdict.upper()}: bundle_sha256={proof['bundle_sha256']}  evidence_files={len(evidence)}")
    for b in blockers:
        print(f"  blocker: {b}")
    return 0 if verdict == "strictly_better" else 1


def verify_bundle_freshness(root: Path) -> tuple[bool, list[str], dict[str, Any] | None]:
    proof_path = root / DRE_DIR / "proof.json"
    if not proof_path.is_file():
        return False, ["missing .dre/proof.json"], None
    proof = read_json(proof_path)
    errors: list[str] = []
    expected_sha = compute_bundle_sha(proof)
    if proof.get("bundle_sha256") != expected_sha:
        errors.append("proof.json bundle_sha256 mismatch (proof file was modified)")
    for item in proof.get("evidence") or []:
        p = root / item["path"]
        if not p.is_file():
            errors.append(f"evidence missing: {item['path']}")
            continue
        if p.stat().st_size != item["bytes"] or sha256_file(p) != item["sha256"]:
            errors.append(f"evidence modified/stale: {item['path']}")
    return (not errors), errors, proof


def cmd_pack_verifier(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    dest = Path(args.out).resolve()
    if dest == root or root in dest.parents:
        print("error: --out must be outside the project root", file=sys.stderr)
        return 2
    if dest.exists():
        if not args.force:
            print(f"error: {dest} already exists (use --force to replace)", file=sys.stderr)
            return 2
        shutil.rmtree(dest)

    def _ignore(directory: str, names: list[str]) -> set[str]:
        return {
            n for n in names
            if n in SKIP_DIRS or n.endswith(".pyc") or n in ("verifier.json", "verifier-rerun.log", "blast-radius-snapshot.json")
        }

    shutil.copytree(root, dest, ignore=_ignore)
    cfg = load_config(root)

    # Preserve blast-radius verification WITHOUT shipping .git in the clean packet.
    snap_written = False
    if (root / ".git").exists():
        base_ref = args.base or cfg.get("blast_radius_base", "HEAD")
        try:
            manifest = _git_base_manifest(root, base_ref)
            manifest["allowed_paths"] = list(cfg["core"].get("allowed_paths") or [])
            write_json(dest / DRE_DIR / "blast-radius-snapshot.json", manifest)
            snap_written = True
        except RuntimeError as exc:
            print(f"warning: could not generate blast-radius snapshot: {exc}", file=sys.stderr)

    commands = read_json(root / DRE_DIR / "commands.json") if (root / DRE_DIR / "commands.json").is_file() else {}
    findings = audit_commands(root)
    lines = [
        "# Fresh-Context Verifier Packet",
        "",
        "You are the **independent Verifier**. Do NOT edit code, tests, thresholds, or `.dre/` results inside the original repo.",
        "**Audit every command below before executing it.** Run reruns inside this clean copy, save the full transcript to a rerun log file, and only sign the **original** repo if every check passes.",
        "",
        f"- Project: `{cfg['name']}` (`mode={cfg['mode']}`, `tier={cfg['tier']}`)",
        f"- Expected verifier: `{cfg['owners']['verifier']}` (must differ from builder `{cfg['owners']['builder']}` and operator `{cfg['owners']['operator']}`)",
        f"- `.git` excluded: **yes** (blast-radius SHA256 snapshot included: **{'yes' if snap_written else 'no'}**)",
        "",
        "## Command Audit (Review Before Running)",
    ]
    if not findings:
        lines.append("- Audit result: **0 findings** (all commands use argv lists with no flagged patterns).")
    else:
        for f in findings:
            lines.append(f"- **[{f['severity'].upper()}]** `{f['source']}`: {f['issue']} — `{f['command']}`")
    lines.extend([
        "",
        "## Configured Commands (exact argv)",
    ])
    for name, entry in commands.items():
        if isinstance(entry, dict) and "cmd" in entry:
            sh_tag = " [SHELL=TRUE — review carefully!]" if entry.get("shell") else " [argv, shell=False]"
            lines.append(f"- `{name}`{sh_tag}: `{format_cmd(entry['cmd'])}`")
    lines.extend([
        "- firewall check: `python3 <dre-skill-dir>/scripts/dre.py firewall --root .`",
    ])
    if snap_written:
        lines.append("- blast-radius check (no `.git` needed): `python3 <dre-skill-dir>/scripts/dre.py blast-radius --root .`")
    lines.extend([
        "- command audit: `python3 <dre-skill-dir>/scripts/dre.py audit-commands --root .`",
        "- proof integrity (against original repo): `python3 <dre-skill-dir>/scripts/dre.py check-proof --root <original-repo>`",
        "",
        "## Note",
        "Builder narration, chat history, and `.git` history are intentionally excluded from this packet.",
    ])
    (dest / "VERIFIER_TASK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"PACK-VERIFIER PASS: clean packet written to {dest} (git_excluded=true, blast_radius_snapshot={snap_written})")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    if not args.confirm_independent:
        print("error: must pass --confirm-independent to sign proof", file=sys.stderr)
        return 1
    expected_v = cfg["owners"]["verifier"]
    if args.by != expected_v:
        print(f"VERIFY REJECTED: --by {args.by!r} does not match owners.verifier {expected_v!r}", file=sys.stderr)
        return 1
    if args.by in (cfg["owners"].get("builder"), cfg["owners"].get("operator")):
        print("VERIFY REJECTED: verifier cannot be the builder or operator", file=sys.stderr)
        return 1
    fresh, errs, proof = verify_bundle_freshness(root)
    if not fresh or proof is None:
        print("VERIFY REJECTED: proof bundle is missing or stale:")
        for e in errs:
            print(f"  - {e}")
        return 1
    if proof.get("verdict") != "strictly_better":
        print(f"VERIFY REJECTED: cannot sign proof with verdict={proof.get('verdict')!r}", file=sys.stderr)
        return 1

    rerun_meta = None
    if cfg.get("tier") == "strict" and not args.rerun_log:
        print("VERIFY REJECTED: strict tier requires --rerun-log from your independent clean-copy rerun", file=sys.stderr)
        return 1
    if args.rerun_log:
        src = Path(args.rerun_log).resolve()
        if not src.is_file() or src.stat().st_size == 0:
            print(f"VERIFY REJECTED: --rerun-log missing or empty: {src}", file=sys.stderr)
            return 1
        saved = root / DRE_DIR / "verifier-rerun.log"
        shutil.copyfile(src, saved)
        rerun_meta = {
            "path": saved.relative_to(root).as_posix(),
            "sha256": sha256_file(saved),
            "bytes": saved.stat().st_size,
        }

    record = {
        "signed": True,
        "by": args.by,
        "method": args.method,
        "confirm_independent": True,
        "bundle_sha256": proof["bundle_sha256"],
        "rerun_log": rerun_meta,
        "signed_at": now_iso(),
    }
    write_json(root / DRE_DIR / "verifier.json", record)
    print(f"VERIFY SIGNED: by={args.by}  bundle_sha256={proof['bundle_sha256']}")
    return 0


def cmd_check_proof(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    fresh, errors, proof = verify_bundle_freshness(root)
    if proof:
        if proof.get("verdict") != "strictly_better":
            errors.append(f"proof verdict is {proof.get('verdict')!r}, not 'strictly_better'")
        nc = (proof.get("behavior") or {}).get("negative_control")
        if (
            not isinstance(nc, dict)
            or nc.get("mutation_detected") is not True
            or type(nc.get("baseline_exit_code")) is not int
            or nc.get("baseline_exit_code") != 0
            or type(nc.get("mutated_exit_code")) is not int
            or nc.get("mutated_exit_code") == 0
        ):
            errors.append("proof lacks executed negative_control record proving oracle failed on mutation")
        else:
            ev_paths = {e.get("path") for e in (proof.get("evidence") or [])}
            if nc.get("log") not in ev_paths:
                errors.append("negative_control log is not sealed in proof evidence[]")
    arch_path = root / DRE_DIR / "archive.json"
    if arch_path.is_file():
        arch = read_json(arch_path)
        ap = root / arch.get("archive_path", "")
        if not ap.is_file() or sha256_file(ap) != arch.get("sha256"):
            errors.append("archive tar missing or SHA256 mismatch")
    else:
        errors.append("missing archive.json")

    v_path = root / DRE_DIR / "verifier.json"
    if not v_path.is_file():
        errors.append("missing verifier.json (unsigned)")
    else:
        v = read_json(v_path)
        if not v.get("signed") or not v.get("confirm_independent"):
            errors.append("verifier.json is not validly signed")
        if v.get("by") != cfg["owners"]["verifier"] or v.get("by") in (cfg["owners"].get("builder"), cfg["owners"].get("operator")):
            errors.append("verifier identity violates role separation")
        if proof and v.get("bundle_sha256") != proof.get("bundle_sha256"):
            errors.append("verifier signature bundle_sha256 does not match proof.json")
        if cfg.get("tier") == "strict":
            rl = v.get("rerun_log")
            if not rl:
                errors.append("strict tier missing rerun_log record in verifier.json")
            else:
                rp = root / rl["path"]
                if not rp.is_file() or rp.stat().st_size != rl["bytes"] or sha256_file(rp) != rl["sha256"]:
                    errors.append("verifier rerun_log missing or modified")

    if errors:
        print("CHECK-PROOF FAIL:")
        for e in errors:
            print(f"  - {e}")
        return 1
    assert proof is not None
    print(f"CHECK-PROOF PASS: fresh, signed, role-separated (bundle_sha256={proof['bundle_sha256']})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    root_opt = argparse.ArgumentParser(add_help=False)
    root_opt.add_argument("--root", default=argparse.SUPPRESS, help="Project root containing .dre/config.json")

    p = argparse.ArgumentParser(prog="dre.py", description="DRE zero-dependency helper CLI")
    p.add_argument("--root", default=None, help="Project root containing .dre/config.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("scan", parents=[root_opt], help="Read-only patch-knowledge & hotspot scan (no init needed)")
    sc.add_argument("path", help="Directory or file to scan")
    sc.add_argument("--limit", type=int, default=20, help="Max git commits to inspect")
    sc.add_argument("--out", help="Optional JSONL path to write candidates")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(func=cmd_scan)

    qs = sub.add_parser("quickstart", parents=[root_opt], help="One-command scan + starter .dre/ scaffold on any messy module")
    qs.add_argument("path", help="Messy directory or file to scan and scaffold")
    qs.add_argument("--name", help="Project/rescue name (auto-derived if omitted)")
    qs.add_argument("--tier", choices=["lite", "standard", "strict"], default="lite")
    qs.add_argument("--mode", choices=["full-core", "partial", "cbse"], default="full-core")
    qs.add_argument("--new-core", help="Suggested non-overlapping target path")
    qs.add_argument("--limit", type=int, default=20)
    qs.add_argument("--operator", default="operator")
    qs.add_argument("--builder", default="builder")
    qs.add_argument("--verifier", default="verifier")
    qs.add_argument("--dry-run", action="store_true")
    qs.add_argument("--force", action="store_true")
    qs.set_defaults(func=cmd_quickstart)

    ini = sub.add_parser("init", parents=[root_opt], help="Initialize .dre/ workspace")
    ini.add_argument("--name", required=True)
    ini.add_argument("--tier", choices=["lite", "standard", "strict"], default="lite")
    ini.add_argument("--mode", choices=["full-core", "partial", "cbse"], default="full-core")
    ini.add_argument("--old-core", action="append", required=True)
    ini.add_argument("--new-core", action="append", required=True)
    ini.add_argument("--allowed-path", action="append")
    ini.add_argument("--forbidden", action="append")
    ini.add_argument("--forbidden-module", action="append")
    ini.add_argument("--no-infer-modules", action="store_true")
    ini.add_argument("--operator", default="operator")
    ini.add_argument("--builder", default="builder")
    ini.add_argument("--verifier", default="verifier")
    ini.add_argument("--force", action="store_true")
    ini.set_defaults(func=cmd_init)

    st = sub.add_parser("status", parents=[root_opt], help="Show workspace summary")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_status)

    ar = sub.add_parser("archive", parents=[root_opt], help="Create sealed SHA256 tar.gz of core.old_paths")
    ar.set_defaults(func=cmd_archive)

    fw = sub.add_parser("firewall", parents=[root_opt], help="AST + pattern firewall scan on core.new_paths")
    fw.add_argument("--allow-empty", action="store_true")
    fw.set_defaults(func=cmd_firewall)

    br = sub.add_parser("blast-radius", parents=[root_opt], help="Verify changes stay inside core.allowed_paths (git or snapshot)")
    br.add_argument("--base", default="HEAD")
    br.set_defaults(func=cmd_blast_radius)

    ac = sub.add_parser("audit-commands", parents=[root_opt], help="Audit configured commands before running them")
    ac.add_argument("--json", action="store_true")
    ac.add_argument("--strict", action="store_true", help="Exit 1 if any medium/high findings exist")
    ac.set_defaults(func=cmd_audit_commands)

    rn = sub.add_parser("run", parents=[root_opt], help="Run configured command (argv only by default) and record log + SHA256")
    rn.add_argument("name")
    rn.add_argument("--allow-shell", action="store_true", help="Explicitly opt into shell=True for entries marked shell:true")
    rn.set_defaults(func=cmd_run)

    bn = sub.add_parser("bench", parents=[root_opt], help="Run interleaved benchmark with bootstrap 95% CI")
    bn.add_argument("--allow-shell", action="store_true")
    bn.set_defaults(func=cmd_bench)

    sr = sub.add_parser("structure", parents=[root_opt], help="Run identical structure metrics on old and new")
    sr.add_argument("--allow-shell", action="store_true")
    sr.set_defaults(func=cmd_structure)

    ex = sub.add_parser("extension", parents=[root_opt], help="Evaluate extension drill cost vectors")
    ex.set_defaults(func=cmd_extension)

    pf = sub.add_parser("proof", parents=[root_opt], help="Seal evidence bundle and compute bundle_sha256")
    pf.add_argument("--no-rerun", action="store_true")
    pf.add_argument("--allow-shell", action="store_true")
    pf.set_defaults(func=cmd_proof)

    pk = sub.add_parser("pack-verifier", parents=[root_opt], help="Create a clean-room copy (no .git, includes blast-radius snapshot)")
    pk.add_argument("--out", required=True)
    pk.add_argument("--base", help="Git base ref for blast-radius snapshot (default: config or HEAD)")
    pk.add_argument("--force", action="store_true")
    pk.set_defaults(func=cmd_pack_verifier)

    vf = sub.add_parser("verify", parents=[root_opt], help="Sign sealed proof bundle as independent verifier")
    vf.add_argument("--by", required=True)
    vf.add_argument("--method", required=True)
    vf.add_argument("--rerun-log", help="Path to verifier's clean-copy rerun log (required on strict tier)")
    vf.add_argument("--confirm-independent", action="store_true")
    vf.set_defaults(func=cmd_verify)

    cp = sub.add_parser("check-proof", parents=[root_opt], help="Verify proof integrity, freshness, archive, negative control, and signature")
    cp.set_defaults(func=cmd_check_proof)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

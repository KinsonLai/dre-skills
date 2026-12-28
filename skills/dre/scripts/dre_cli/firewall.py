"""Two-layer import firewall (Python AST + JS/TS parser + patterns) and blast-radius checks."""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
from pathlib import Path
from typing import Any

from .common import (
    DRE_DIR,
    FIREWALL_CAVEAT,
    JS_TS_EXTS,
    PACKET_EXCLUDED_FILES,
    SKIP_DIRS,
    _subproc,
    canonical_json,
    expand_paths,
    find_root,
    is_overlap,
    load_config,
    now_iso,
    print_teaching_error,
    read_json,
    sha256_bytes,
    sha256_file,
)
from .jsts import js_firewall_errors
from .scan import _derive_module_names


def _const_str(node: ast.AST, str_consts: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in str_consts:
        return str_consts[node.id]
    if isinstance(node, ast.JoinedStr):
        parts = [_const_str(v, str_consts) for v in node.values]
        return "".join(parts) if all(p is not None for p in parts) else None
    if isinstance(node, ast.FormattedValue):
        return _const_str(node.value, str_consts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _const_str(node.left, str_consts)
        right = _const_str(node.right, str_consts)
        return (left + right) if (left is not None and right is not None) else None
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
        if norm == fm_norm or norm.startswith(fm_norm + ".") or f".{fm_norm}." in f".{norm}." or norm.endswith("." + fm_norm):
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


_FROM_IMPORT_ALIASES = {
    ("importlib", "import_module"): "import_module",
    ("importlib", "util"): "importlib_util",
    ("importlib.util", "spec_from_file_location"): "importlib_util",
    ("builtins", "__import__"): "dunder_import",
    ("runpy", "run_module"): "runpy",
    ("runpy", "run_path"): "runpy",
}


def _collect_py_aliases(tree: ast.Module) -> dict[str, set[str]]:
    aliases: dict[str, set[str]] = {
        "importlib": {"importlib"}, "import_module": set(), "importlib_util": set(),
        "runpy": {"runpy"}, "sys": {"sys"}, "builtins": {"builtins"},
        "dunder_import": {"__import__"}, "source_loader": {"SourceFileLoader"},
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                key = a.name if a.name in aliases else "importlib_util" if a.name == "importlib.util" else None
                if key:
                    aliases[key].add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                key = _FROM_IMPORT_ALIASES.get((node.module, a.name))
                key = key or ("source_loader" if a.name == "SourceFileLoader" else None)
                if key:
                    aliases[key].add(a.asname or a.name)
    # Assignment aliases: imp = __import__ / im = importlib.import_module
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        name, val = node.targets[0].id, node.value
        attr = val.attr if isinstance(val, ast.Attribute) else None
        key = {"import_module": "import_module", "SourceFileLoader": "source_loader"}.get(attr or "")
        key = key or ("dunder_import" if isinstance(val, ast.Name) and val.id in aliases["dunder_import"] else None)
        key = key or ("source_loader" if isinstance(val, ast.Name) and val.id in aliases["source_loader"] else None)
        if key:
            aliases[key].add(name)
    return aliases


def _collect_py_str_consts(tree: ast.Module) -> dict[str, str]:
    consts: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            val = _const_str(node.value, consts)
            if val is not None:
                consts[node.targets[0].id] = val
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            val = _const_str(node.value, consts)
            if val is not None:
                consts[node.target.id] = val
    return consts


def _is_attr_of(expr: ast.AST, roots: set[str], attr: str, importlib_aliases: set[str]) -> bool:
    if not (isinstance(expr, ast.Attribute) and expr.attr == attr):
        return False
    if isinstance(expr.value, ast.Name) and expr.value.id in roots:
        return True
    return (
        isinstance(expr.value, ast.Attribute)
        and isinstance(expr.value.value, ast.Name)
        and expr.value.value.id in importlib_aliases
        and expr.value.attr == "util"
        and attr == "spec_from_file_location"
    )


def _check_py_import_node(rel: str, node: ast.stmt, forbidden_mods: list[str]) -> list[str]:
    errs: list[str] = []
    lineno = getattr(node, "lineno", 1)
    if isinstance(node, ast.Import):
        for a in node.names:
            hit = _matches_module(a.name, forbidden_mods)
            if hit:
                errs.append(f"{rel}:{lineno}: AST forbidden import {a.name!r} (matches {hit!r})")
    elif isinstance(node, ast.ImportFrom):
        mod = node.module or ""
        if mod:
            hit = _matches_module(mod, forbidden_mods)
            if hit:
                errs.append(f"{rel}:{lineno}: AST forbidden from-import {mod!r} (matches {hit!r})")
        for a in node.names:
            full = f"{mod}.{a.name}" if mod else a.name
            hit = _matches_module(full, forbidden_mods) or _matches_module(a.name, forbidden_mods)
            if hit:
                errs.append(f"{rel}:{lineno}: AST forbidden import target {full!r} (matches {hit!r})")
    return errs


def _check_py_call_node(
    rel: str,
    node: ast.Call,
    aliases: dict[str, set[str]],
    consts: dict[str, str],
    forbidden_mods: list[str],
    old_paths: list[str],
    allow_dynamic: bool,
) -> list[str]:
    fn = node.func
    lineno = getattr(node, "lineno", 1)
    il = aliases["importlib"]
    first = _const_str(node.args[0], consts) if node.args else None
    is_dyn = (
        (isinstance(fn, ast.Name) and fn.id in (aliases["dunder_import"] | aliases["import_module"]))
        or _is_attr_of(fn, aliases["builtins"], "__import__", il)
        or _is_attr_of(fn, il, "import_module", il)
    )
    if is_dyn:
        if first is not None:
            hit = _matches_module(first, forbidden_mods)
            return [f"{rel}:{lineno}: AST dynamic import of forbidden {first!r} (matches {hit!r})"] if hit else []
        return [] if allow_dynamic else [f"{rel}:{lineno}: AST dynamic import with non-literal argument blocked (bypass risk)"]

    is_spec = (isinstance(fn, ast.Name) and fn.id in aliases["importlib_util"]) or _is_attr_of(fn, aliases["importlib_util"], "spec_from_file_location", il)
    if is_spec:
        arg = _const_str(node.args[1], consts) if len(node.args) >= 2 else first
        if arg is not None:
            hit = _matches_path_like(arg, forbidden_mods, old_paths)
            return [f"{rel}:{lineno}: AST spec_from_file_location targets forbidden {arg!r} (matches {hit!r})"] if hit else []
        return [] if allow_dynamic else [f"{rel}:{lineno}: AST spec_from_file_location with non-literal path blocked (bypass risk)"]

    is_runpy = (
        (isinstance(fn, ast.Name) and fn.id in aliases["runpy"])
        or _is_attr_of(fn, aliases["runpy"], "run_module", il)
        or _is_attr_of(fn, aliases["runpy"], "run_path", il)
    )
    if is_runpy:
        if first is not None:
            hit = _matches_path_like(first, forbidden_mods, old_paths)
            return [f"{rel}:{lineno}: AST runpy targets forbidden {first!r} (matches {hit!r})"] if hit else []
        return [] if allow_dynamic else [f"{rel}:{lineno}: AST runpy with non-literal target blocked (bypass risk)"]

    if isinstance(fn, ast.Name) and fn.id in ("exec", "eval") and not allow_dynamic:
        return [f"{rel}:{lineno}: AST {fn.id}() blocked as potential firewall bypass"]
    if isinstance(fn, ast.Attribute) and fn.attr in ("exec", "eval") and not allow_dynamic:
        return [f"{rel}:{lineno}: AST .{fn.attr}() blocked as potential firewall bypass"]
    if (isinstance(fn, ast.Name) and fn.id in aliases["source_loader"]) or (
        isinstance(fn, ast.Attribute) and fn.attr == "SourceFileLoader"
    ):
        arg = _const_str(node.args[1], consts) if len(node.args) >= 2 else None
        if arg is not None:
            hit = _matches_path_like(arg, forbidden_mods, old_paths)
            return [f"{rel}:{lineno}: AST SourceFileLoader targets forbidden {arg!r} (matches {hit!r})"] if hit else []
        return [] if allow_dynamic else [f"{rel}:{lineno}: AST SourceFileLoader with non-literal path blocked (bypass risk)"]
    if _is_attr_of(fn, aliases["sys"], "modules", il) is False and isinstance(fn, ast.Attribute) and fn.attr in ("get", "__getitem__") and _is_attr_of(fn.value, aliases["sys"], "modules", il):
        key = _const_str(node.args[0], consts) if node.args else None
        if key is not None:
            hit = _matches_module(key, forbidden_mods)
            return [f"{rel}:{lineno}: AST sys.modules.{fn.attr} targeting forbidden {key!r} (matches {hit!r})"] if hit else []
        return [] if allow_dynamic else [f"{rel}:{lineno}: AST dynamic sys.modules.{fn.attr}(...) lookup blocked (bypass risk)"]
    if isinstance(fn, ast.Name) and fn.id == "getattr" and len(node.args) >= 2 and not allow_dynamic:
        attr_name = _const_str(node.args[1], consts)
        if attr_name in ("__import__", "import_module", "spec_from_file_location", "run_module", "run_path", "exec", "eval"):
            return [f"{rel}:{lineno}: AST getattr(..., {attr_name!r}) dynamic import lookup blocked"]
        if attr_name is None and isinstance(node.args[0], ast.Name) and node.args[0].id in (
            aliases["builtins"] | aliases["importlib"] | aliases["sys"]
        ):
            return [f"{rel}:{lineno}: AST getattr on builtins/importlib/sys with non-literal name blocked (bypass risk)"]
    return []


def _ast_firewall_errors(rel: str, text: str, forbidden_mods: list[str], old_paths: list[str], allow_dynamic: bool) -> list[str]:
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno or 1}: Python syntax error prevents AST firewall check: {exc.msg}"]
    aliases = _collect_py_aliases(tree)
    consts = _collect_py_str_consts(tree)
    errs: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            errs.extend(_check_py_import_node(rel, node, forbidden_mods))
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "__dict__":
            key = _const_str(node.slice, consts)
            if not allow_dynamic and key in ("exec", "eval", "__import__", "import_module"):
                errs.append(f"{rel}:{getattr(node, 'lineno', 1)}: AST __dict__[{key!r}] dynamic lookup blocked")
            elif not allow_dynamic and key is None:
                errs.append(f"{rel}:{getattr(node, 'lineno', 1)}: AST __dict__[...] dynamic lookup blocked (bypass risk)")
        elif isinstance(node, ast.Subscript) and _is_attr_of(node.value, aliases["sys"], "modules", aliases["importlib"]):
            key = _const_str(node.slice, consts)
            if key is not None:
                hit = _matches_module(key, forbidden_mods)
                if hit:
                    errs.append(f"{rel}:{getattr(node, 'lineno', 1)}: AST sys.modules access targeting forbidden {key!r} (matches {hit!r})")
            elif not allow_dynamic:
                errs.append(f"{rel}:{getattr(node, 'lineno', 1)}: AST dynamic sys.modules[...] lookup blocked (set allow_dynamic_imports=true to override)")
        elif isinstance(node, ast.Call):
            errs.extend(_check_py_call_node(rel, node, aliases, consts, forbidden_mods, old_paths, allow_dynamic))
    return errs


def check_firewall(root: Path, cfg: dict[str, Any], allow_empty: bool = False) -> tuple[bool, list[str]]:
    # Resolve root the same way expand_paths resolves files: on macOS the
    # temp dir is a /var -> /private/var symlink and on Windows temp paths
    # may use 8.3 short names, so an unresolved root makes every resolved
    # core file look like it escapes the project. A real symlink inside the
    # tree pointing outside still resolves outside the resolved root.
    root = root.resolve()
    errors: list[str] = []
    core = cfg["core"]
    old_paths = core["old_paths"]
    new_paths = core["new_paths"]
    overlap = is_overlap(root, old_paths, new_paths)
    if overlap:
        errors.append(f"old/new paths overlap: {overlap}")
    patterns = list(core.get("forbidden_patterns") or [])
    # Always union freshly derived names: configs written before a
    # layout fix (e.g. src-layout) must not keep a stale, incomplete
    # forbidden list. Only an explicit opt-out disables inference.
    forbidden_mods = sorted(set(core.get("forbidden_modules") or []))
    if core.get("infer_forbidden_modules", True):
        forbidden_mods = sorted(set(forbidden_mods) | set(_derive_module_names(root, old_paths, new_paths)))
    allow_dynamic = bool(core.get("allow_dynamic_imports", False))
    if not patterns and not forbidden_mods and not old_paths and not allow_empty:
        return False, ["no forbidden_patterns, forbidden_modules, or old_paths configured"]
    files = expand_paths(root, new_paths)
    if not files:
        return False, [f"no files found under core.new_paths ({new_paths}) — create the new implementation or run 'dre.py next'"]
    compiled = [(pat, re.compile(pat[3:]) if pat.startswith("re:") else None) for pat in patterns]
    for f in files:
        try:
            rel = f.relative_to(root).as_posix()
        except ValueError:
            errors.append(f"{f}: core file resolves outside project root (symlink escape?) — firewall fails closed")
            continue
        if f.is_symlink():
            errors.append(f"{rel}: core file is a symlink — firewall fails closed (replace with a real file)")
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            errors.append(f"{rel}: cannot read/decode as UTF-8 ({exc}) — firewall fails closed instead of skipping")
            continue
        ext = f.suffix.lower()
        if ext == ".py" and forbidden_mods:
            errors.extend(_ast_firewall_errors(rel, text, forbidden_mods, old_paths, allow_dynamic))
        elif ext in JS_TS_EXTS and (forbidden_mods or old_paths):
            errors.extend(js_firewall_errors(rel, text, forbidden_mods, old_paths, allow_dynamic))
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
        print("  why: new_paths must not depend on old_paths (prevents fake rewrites that wrap legacy code).")
        print("  fix: remove the forbidden import/pattern in core.new_paths, then re-run 'dre.py firewall'.")
        print(f"  note: {FIREWALL_CAVEAT}")
        return 1
    core = cfg["core"]
    n_files = len(expand_paths(root, core["new_paths"]))
    n_pats = len(core.get("forbidden_patterns") or [])
    n_mods = len(set(core.get("forbidden_modules") or []) | (set(_derive_module_names(root, core["old_paths"], core["new_paths"])) if core.get("infer_forbidden_modules", True) else set()))
    print(f"FIREWALL PASS: {n_files} file(s) clean ({n_mods} module rule(s), {n_pats} pattern(s))")
    print(f"  note: {FIREWALL_CAVEAT}")
    return 0


def _git_base_manifest(root: Path, base_ref: str = "HEAD") -> dict[str, Any]:
    cp_rev = _subproc(["git", "rev-parse", base_ref], root, timeout=15)
    if cp_rev.returncode != 0:
        raise RuntimeError(f"git rev-parse {base_ref} failed: {cp_rev.stderr.strip()}")
    base_commit = cp_rev.stdout.strip()
    cp_tree = subprocess.run(["git", "ls-tree", "-r", "-z", base_commit], cwd=str(root), shell=False, capture_output=True, timeout=30)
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
        proc = subprocess.run(
            ["git", "cat-file", "--batch"],
            cwd=str(root),
            shell=False,
            input=("\n".join(oid for _, oid in entries) + "\n").encode("ascii"),
            capture_output=True,
            timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"git cat-file failed: {proc.stderr.decode('utf-8', 'replace').strip()}")
        buf, pos = proc.stdout, 0
        for rel_path, _oid in entries:
            nl = buf.index(b"\n", pos)
            size = int(buf[pos:nl].decode("ascii").split()[2])
            start = nl + 1
            base_files[rel_path] = sha256_bytes(buf[start : start + size])
            pos = start + size + 1
    base_files = dict(sorted(base_files.items()))
    return {
        "base_ref": base_ref,
        "base_commit": base_commit,
        "base_manifest_sha256": sha256_bytes(canonical_json(base_files)),
        "base_files": base_files,
        "created_at": now_iso(),
    }


def _blast_radius_against_manifest(root: Path, manifest: dict[str, Any], allowed: list[str]) -> tuple[bool, list[str], list[str], str]:
    base_files = manifest.get("base_files")
    if not isinstance(base_files, dict) or not base_files or not all(
        isinstance(k, str) and isinstance(v, str) and len(v) == 64 for k, v in base_files.items()
    ):
        return False, [], ["blast-radius snapshot base_files missing/invalid — failing closed"], "snapshot"
    snap_allowed = manifest.get("allowed_paths")
    if snap_allowed is not None and [str(a).rstrip("/") for a in snap_allowed] != allowed:
        return False, [], ["blast-radius snapshot allowed_paths does not match config — failing closed"], "snapshot"
    expected = sha256_bytes(canonical_json(base_files))
    if manifest.get("base_manifest_sha256") != expected:
        return False, [], ["blast-radius snapshot base_manifest_sha256 mismatch (snapshot tampered)"], "snapshot"
    proof_path = root / DRE_DIR / "proof.json"
    if proof_path.is_file():
        p_br = read_json(proof_path).get("blast_radius")
        if p_br and p_br.get("base_manifest_sha256") and p_br["base_manifest_sha256"] != expected:
            return False, [], ["blast-radius snapshot does not match proof.json base_manifest_sha256"], "snapshot"
    cur_files: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not (p.is_file() or p.is_symlink()):
            continue
        rel = p.relative_to(root).as_posix()
        in_allowed = any(rel == a or rel.startswith(a + "/") for a in allowed)
        if rel.startswith(f"{DRE_DIR}/"):
            continue
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts) and not in_allowed:
            continue
        if p.name.endswith(".pyc") or rel in PACKET_EXCLUDED_FILES:
            continue
        cur_files[rel] = sha256_file(p) if p.is_file() and not p.is_symlink() else "symlink:" + str(p.readlink() if p.is_symlink() else "")
    def _unchanged(k: str) -> bool:
        if base_files.get(k) == cur_files.get(k):
            return True
        # Windows checkouts (core.autocrlf) materialize CRLF worktree files
        # while the git blob in the snapshot is LF; a line-ending-only
        # difference is not an edit (git itself reports it clean).
        p = root / k
        if k in base_files and p.is_file() and not p.is_symlink():
            data = p.read_bytes()
            if b"\r\n" in data:
                return sha256_bytes(data.replace(b"\r\n", b"\n")) == base_files[k]
        return False

    changed = sorted(k for k in set(base_files) | set(cur_files) if not k.startswith(f"{DRE_DIR}/") and not _unchanged(k))
    violations = [rel for rel in changed if not any(rel == a or rel.startswith(a + "/") for a in allowed)]
    return (not violations), changed, violations, "snapshot"


def evaluate_blast_radius(root: Path, cfg: dict[str, Any], base: str = "HEAD") -> tuple[bool, list[str], list[str], str]:
    allowed = [p.rstrip("/") for p in (cfg["core"].get("allowed_paths") or [])]
    if not allowed:
        raise ValueError("core.allowed_paths is empty")
    if (root / ".git").exists():
        cp = _subproc(["git", "diff", "--name-only", base], root, timeout=15)
        if cp.returncode != 0:
            raise RuntimeError(f"git diff failed: {cp.stderr.strip()}")
        changed = [ln.strip() for ln in cp.stdout.splitlines() if ln.strip()]
        untracked = _subproc(["git", "ls-files", "--others", "--exclude-standard"], root, timeout=15)
        if untracked.returncode == 0:
            changed.extend(ln.strip() for ln in untracked.stdout.splitlines() if ln.strip())
        changed = sorted({c for c in changed if not c.startswith(f"{DRE_DIR}/")})
        violations = [rel for rel in changed if not any(rel == a or rel.startswith(a + "/") for a in allowed)]
        return (not violations), changed, violations, "git"
    snap_path = root / DRE_DIR / "blast-radius-snapshot.json"
    if snap_path.is_file():
        manifest = read_json(snap_path)
        if base and manifest.get("base_ref") and base != manifest["base_ref"]:
            raise RuntimeError(f"no .git directory; snapshot covers base_ref={manifest['base_ref']!r}, cannot diff against {base!r}")
        return _blast_radius_against_manifest(root, manifest, allowed)
    raise RuntimeError("no .git directory and no .dre/blast-radius-snapshot.json found")


def cmd_blast_radius(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    try:
        ok, changed, violations, source = evaluate_blast_radius(root, cfg, base=args.base)
    except (ValueError, RuntimeError) as exc:
        print_teaching_error(str(exc), "partial mode needs git or a packed SHA256 snapshot to detect leaked edits.", "initialize git or re-pack via 'dre.py pack-verifier'.")
        return 2
    allowed = [p.rstrip("/") for p in (cfg["core"].get("allowed_paths") or [])]
    if not ok:
        print(f"BLAST-RADIUS FAIL ({source}): edits leaked outside allowed_paths:")
        for v in violations:
            print(f"  - {v}")
        print(f"  fix: revert unexpected edits outside {allowed}, or expand allowed_paths with approval.")
        return 1
    print(f"BLAST-RADIUS PASS ({source}): {len(changed)} changed file(s) within {allowed}")
    return 0

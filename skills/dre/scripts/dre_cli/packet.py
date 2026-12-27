"""Clean-room verifier packet + sealed source manifest (secret/symlink safe).

This module is the real pack-verifier path (imported by verify.py/cli.py):
manual copy that excludes secret files/dirs, never follows symlinks, packs
configured core paths even under skipped directories, and refuses --force
deletion of anything that is not a previous packet.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .common import (
    DRE_DIR,
    SKIP_DIRS,
    find_root,
    format_cmd,
    load_config,
    print_teaching_error,
    read_json,
    sha256_file,
    write_json,
)
from .firewall import _git_base_manifest
from .safety import audit_commands


_SECRET_DIRS = {".aws", ".ssh", ".gnupg", ".azure", ".kube"}
_SECRET_FILE_NAMES = {".npmrc", ".pypirc", ".netrc", ".git-credentials"}
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks")


def is_secret_path(path: Path) -> bool:
    """True for files that must never enter a verifier packet or a proof hash."""
    name = path.name.lower()
    if any(part.lower() in _SECRET_DIRS for part in path.parts):
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    if name in _SECRET_FILE_NAMES or name.endswith(_SECRET_SUFFIXES):
        return True
    if name.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")):
        return True
    return bool(any(k in name for k in ("secret", "credential"))) * (path.suffix.lower() not in {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".go", ".rs", ".java", ".rb", ".php", ".c", ".h", ".cpp"}) == 1


_HARD_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache"}


def _configured_core_paths(cfg: dict[str, Any] | None) -> list[str]:
    if not cfg:
        return []
    core = cfg.get("core") or {}
    paths: list[str] = []
    for key in ("old_paths", "new_paths", "allowed_paths"):
        for rel in core.get(key) or []:
            if isinstance(rel, str) and rel and rel not in paths:
                paths.append(rel)
    return paths


def _walk_repo_files(root: Path, cfg: dict[str, Any] | None = None) -> list[Path]:
    """All entries under root without following symlinks (symlinks listed, not traversed).

    Configured core paths are walked even when they live under a normally
    skipped directory (build/, dist/, node_modules/, ...): the skip list
    must never become a blind spot for the code the proof certifies.
    """
    out: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        rel = p.relative_to(root).as_posix()
        if rel not in seen:
            seen.add(rel)
            out.append(p)

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        kept: list[str] = []
        for d in sorted(dirnames):
            p = base / d
            if p.is_symlink():
                _add(p)  # record the link itself; never traverse it
            elif d not in SKIP_DIRS and d != DRE_DIR:
                kept.append(d)
        dirnames[:] = kept
        for f in sorted(filenames):
            if not f.endswith(".pyc"):
                _add(base / f)
    for rel in _configured_core_paths(cfg):
        target = root / rel
        if target.is_symlink() or target.is_file():
            if target.exists() or target.is_symlink():
                _add(target)
            continue
        if not target.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
            base = Path(dirpath)
            kept = []
            for d in sorted(dirnames):
                p = base / d
                if p.is_symlink():
                    _add(p)
                elif d not in _HARD_SKIP_DIRS:
                    kept.append(d)
            dirnames[:] = kept
            for f in sorted(filenames):
                if not f.endswith(".pyc"):
                    _add(base / f)
    return sorted(out, key=lambda p: p.relative_to(root).as_posix())


def source_manifest(root: Path, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Hash-bind the exact tree the proof certifies (code, oracle, tests, docs).

    Secret files are recorded by name only (no content hash, which would be
    brute-forceable); symlinks are recorded by target string, never followed.
    `.dre/` evidence is bound separately via proof['evidence'].
    """
    manifest: list[dict[str, Any]] = []
    for p in _walk_repo_files(root, cfg):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            manifest.append({"path": rel, "symlink_target": os.readlink(p)})
        elif is_secret_path(p.relative_to(root)):
            manifest.append({"path": rel, "excluded_secret": True})
        elif p.is_file():
            manifest.append({"path": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size})
    return manifest




def cmd_pack_verifier(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    if Path(args.out).is_symlink():
        print_teaching_error("--out must not be a symlink", "following a symlinked output path could delete or overwrite an unintended directory.", "pass a real temp path like /tmp/dre-verify-packet.")
        return 2
    dest = Path(args.out).resolve()
    if dest == root or root in dest.parents or dest in root.parents or dest.parent == dest or dest == Path.home().resolve():
        print_teaching_error("--out must be outside the project root and not an ancestor of it", "packing inside the repo pollutes the tree, and --force must never delete the project or any ancestor directory.", "pass a temp path like /tmp/dre-verify-packet.")
        return 2
    cfg = load_config(root)
    # Precompute the blast-radius snapshot before touching dest: partial
    # mode fails closed when there is no git/snapshot evidence to pack.
    snap_manifest: dict[str, Any] | None = None
    snap_error: str | None = None
    if (root / ".git").exists():
        try:
            snap_manifest = _git_base_manifest(root, args.base or cfg.get("blast_radius_base", "HEAD"))
            snap_manifest["allowed_paths"] = list(cfg["core"].get("allowed_paths") or [])
        except RuntimeError as exc:
            snap_error = str(exc)
    elif (root / DRE_DIR / "blast-radius-snapshot.json").is_file():
        try:
            snap_manifest = read_json(root / DRE_DIR / "blast-radius-snapshot.json")
        except (ValueError, OSError) as exc:
            snap_error = f"existing blast-radius snapshot unreadable: {exc}"
    if cfg.get("mode") == "partial" and snap_manifest is None:
        print_teaching_error(
            f"partial mode cannot pack a verifier packet without blast-radius evidence ({snap_error or 'no .git and no snapshot'})",
            "without git or a SHA256 snapshot there is no evidence edits stayed inside allowed_paths; packing anyway would ship a vacuous check.",
            "initialize git (commit the base state) or run pack-verifier from a repo with .git, then retry.",
        )
        return 2
    if dest.exists():
        if not args.force:
            print_teaching_error(f"{dest} already exists", "refusing to overwrite an existing directory without confirmation.", "pass --force or choose a fresh directory.")
            return 2
        if not dest.is_dir():
            print_teaching_error(f"{dest} exists and is not a directory", "--force only replaces a previous verifier packet directory.", "choose a fresh directory path.")
            return 2
        # --force may only delete a previous packet (marker file) or an
        # empty directory — never an arbitrary populated directory.
        if any(dest.iterdir()) and not (dest / "VERIFIER_TASK.md").is_file():
            print_teaching_error(f"{dest} is a non-empty directory without a VERIFIER_TASK.md packet marker", "--force refuses to recursively delete a directory that is not a previous verifier packet.", "choose a fresh directory, or delete it yourself if you really mean to.")
            return 2
        shutil.rmtree(dest)

    # Manual copy: never follow symlinks (inside, outside, or dangling) and
    # never copy secret files/dirs into the packet.
    excluded_secrets = 0
    excluded_symlinks = 0
    dest.mkdir(parents=True)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        rel_dir = base.relative_to(root)
        kept: list[str] = []
        for d in sorted(dirnames):
            p = base / d
            if p.is_symlink():
                excluded_symlinks += 1
            elif d in SKIP_DIRS or d.lower() in _SECRET_DIRS:
                if d.lower() in _SECRET_DIRS:
                    excluded_secrets += 1
            else:
                kept.append(d)
                (dest / rel_dir / d).mkdir(parents=True, exist_ok=True)
        dirnames[:] = kept
        for f in sorted(filenames):
            p = base / f
            if p.is_symlink():
                excluded_symlinks += 1
                continue
            if f.endswith(".pyc") or f in ("verifier.json", "verifier-rerun.log", "blast-radius-snapshot.json"):
                continue
            if is_secret_path(rel_dir / f):
                excluded_secrets += 1
                continue
            target = dest / rel_dir / f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target, follow_symlinks=False)
    snap_written = False
    if snap_manifest is not None:
        write_json(dest / DRE_DIR / "blast-radius-snapshot.json", snap_manifest)
        snap_written = True
    elif snap_error:
        print(f"warning: could not generate blast-radius snapshot: {snap_error}", file=sys.stderr)

    # Configured core paths living under skipped dirs (build/, node_modules/)
    # are part of the certified tree: pack them too (secrets/symlinks still excluded).
    for p in _walk_repo_files(root, cfg):
        rel = p.relative_to(root)
        if (dest / rel).exists() or p.is_symlink() or not p.is_file():
            continue
        if p.name.endswith(".pyc") or p.name in ("verifier.json", "verifier-rerun.log", "blast-radius-snapshot.json"):
            continue
        if is_secret_path(rel):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target, follow_symlinks=False)
    commands = read_json(root / DRE_DIR / "commands.json") if (root / DRE_DIR / "commands.json").is_file() else {}
    findings = audit_commands(root)
    lines = [
        "# Fresh-Context Verifier Packet", "",
        "You are the **independent Verifier**. Do NOT edit code, tests, thresholds, or `.dre/` results inside the original repo.",
        "**Audit every command below before executing it.** Capture reruns (including `exit=0` lines) into a rerun log.", "",
        f"- Project: `{cfg['name']}` (`mode={cfg['mode']}`, `tier={cfg['tier']}`)",
        f"- Expected verifier: `{cfg['owners']['verifier']}` (must differ from `{cfg['owners']['builder']}` and `{cfg['owners']['operator']}`)",
        f"- `.git` excluded: **yes** (blast-radius SHA256 snapshot included: **{'yes' if snap_written else 'no'}**)", "",
        "## Command Audit (Review Before Running)",
    ]
    lines.extend(["- Audit result: **0 findings**."] if not findings else [f"- **[{f['severity'].upper()}]** `{f['source']}`: {f['issue']} — `{f['command']}`" for f in findings])
    lines.extend(["", "## Configured Commands (exact argv)"])
    for name, entry in commands.items():
        if isinstance(entry, dict) and "cmd" in entry:
            lines.append(f"- `{name}`{' [SHELL=TRUE — review!]' if entry.get('shell') else ' [argv, shell=False]'}: `{format_cmd(entry['cmd'])}`")
    lines.append("- firewall check: `python3 <dre-skill-dir>/scripts/dre.py firewall --root .`")
    if snap_written:
        lines.append("- blast-radius check (no `.git` needed): `python3 <dre-skill-dir>/scripts/dre.py blast-radius --root .`")
    lines.extend(["- command audit: `python3 <dre-skill-dir>/scripts/dre.py audit-commands --root . --strict`", "- proof integrity (against original repo): `python3 <dre-skill-dir>/scripts/dre.py check-proof --root <original-repo>`", "", "## Note", "Builder narration, chat history, and `.git` history are intentionally excluded from this packet.", f"Secret files/dirs excluded: {excluded_secrets}; symlinks excluded (never followed): {excluded_symlinks}. If a check needs a secret, it is not verifier-runnable by design."])
    (dest / "VERIFIER_TASK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"PACK-VERIFIER PASS: clean packet written to {dest} (git_excluded=true, blast_radius_snapshot={snap_written}, secrets_excluded={excluded_secrets}, symlinks_excluded={excluded_symlinks})")
    return 0



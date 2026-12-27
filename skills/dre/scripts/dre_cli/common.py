"""Shared constants, filesystem/JSON/git helpers, safe argv execution, and teaching errors."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DRE_DIR = ".dre"
SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    ".venv",
    "venv",
}
MARKER_RE = re.compile(r"(?<!-)\b(TODO|FIXME|HACK|XXX|WORKAROUND|BUG|KLUDGE)\b", re.IGNORECASE)
COST_FIELDS = ("files_touched", "modules_touched", "core_files_touched", "public_changes", "loc_changed")
PACKET_EXCLUDED_FILES = {"VERIFIER_TASK.md", "verifier.json", "verifier-rerun.log"}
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
    "static AST + JS/TS import + pattern check only (not a runtime sandbox); "
    "pair with runtime isolation and independent verifier review"
)
JS_TS_EXTS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}


class CommandSafetyError(RuntimeError):
    """Raised when a configured command violates default argv-only execution."""


def teaching_error(what: str, why: str, fix: str) -> str:
    """Format an actionable error explaining what failed, why DRE blocks it, and how to fix it."""
    return f"error: {what}\n  why: {why}\n  fix: {fix}"


def print_teaching_error(what: str, why: str, fix: str) -> None:
    print(teaching_error(what, why, fix), file=sys.stderr)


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
    raise SystemExit(
        teaching_error(
            "could not find .dre/config.json",
            "DRE commands need a workspace config to know old/new paths, tier, and role boundaries.",
            "run 'dre.py quickstart <path/to/messy-module>' (or pass --root <project-dir>).",
        )
    )


def load_config(root: Path) -> dict[str, Any]:
    cfg_path = root / DRE_DIR / "config.json"
    if not cfg_path.is_file():
        raise SystemExit(
            teaching_error(
                f"missing {cfg_path}",
                "no DRE workspace is initialized at this root.",
                f"run 'dre.py quickstart <old_path>' or 'dre.py init --root \"{root}\" ...'.",
            )
        )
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
        target = root / rel
        if not os.path.lexists(target):
            continue
        if not target.is_dir():
            items = [target]
        else:
            hard_skip = {".git", "__pycache__", ".pytest_cache", ".mypy_cache"}
            items = [
                p
                for p in sorted(target.rglob("*"))
                if (p.is_file() or p.is_symlink())
                and not any(part in hard_skip for part in p.relative_to(target).parts)
            ]
        for p in items:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                files.append(p if p.is_symlink() else rp)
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
    """Execute argv lists with shell=False by default; string commands need double opt-in."""
    if isinstance(cmd, list):
        if not cmd or not all(isinstance(x, str) and len(x) > 0 for x in cmd):
            raise CommandSafetyError(
                teaching_error(
                    "invalid argv command list",
                    "argv commands must be a non-empty list of non-empty strings for safe shell=False execution.",
                    "set cmd to e.g. [\"python3\", \"oracle.py\", \"--impl\", \"old\"].",
                )
            )
        return _subproc(cmd, cwd, timeout=timeout), False
    if isinstance(cmd, str):
        if not entry_shell:
            raise CommandSafetyError(
                teaching_error(
                    f"refusing string command without shell opt-in: {cmd!r}",
                    "DRE disables shell=True by default to prevent injection and hidden chaining.",
                    "convert cmd to an argv list (e.g. [\"python3\", \"script.py\"]), or set \"shell\": true and pass --allow-shell.",
                )
            )
        if not allow_shell:
            raise CommandSafetyError(
                teaching_error(
                    f"command requests \"shell\": true ({cmd!r})",
                    "shell execution requires explicit caller consent so unreviewed configs cannot run arbitrary shell syntax.",
                    "run 'dre.py audit-commands --strict' first, then re-run with --allow-shell only if you trust it.",
                )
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

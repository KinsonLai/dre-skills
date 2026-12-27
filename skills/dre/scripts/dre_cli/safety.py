"""Command auditing (argv, inline eval, network, file-write one-liners) and safe execution."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from .common import (
    DRE_DIR,
    CommandSafetyError,
    find_root,
    format_cmd,
    now_iso,
    print_teaching_error,
    read_json,
    run_cmd,
    sha256_file,
    ts_compact,
    write_json,
)

SHELL_META_RE = re.compile(r"(&&|\|\||[;|`<>]|\$\(|\n)")
SUSPICIOUS_CMD_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "network fetch tool",
        re.compile(
            r"\b(curl|wget|nc|netcat|socat|ssh|scp|ftp|Invoke-WebRequest|iwr|irm|DownloadString)\b"
            r"(?!\.(?:py|m?js|cjs|tsx?|jsx|go|rs|rb|md|txt|json|yaml|yml)\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "network one-liner",
        re.compile(
            r"\b(urllib\.request|http\.client|requests\.(get|post|put|delete|head|patch)|"
            r"httpx|aiohttp|socket\.(create_connection|connect|socket)|"
            r"https?\.request|net\.connect|axios|undici)\b|\bfetch\s*\(",
            re.IGNORECASE,
        ),
    ),
    (
        "destructive or privilege command",
        re.compile(r"\b(rm\s+-[a-z]*r[a-z]*f|rm\s+-f|rmdir\s+/s|sudo|chmod|chown|mkfs|dd\s+if=)\b", re.IGNORECASE),
    ),
    (
        "file-write or deletion one-liner",
        re.compile(
            r"(\.write_text\s*\(|\.write_bytes\s*\(|"
            r"\bopen\s*\([^)]*['\"][wax+][b+]*['\"]|"
            r"\bshutil\.(rmtree|copy|copy2|copytree|move)\s*\(|"
            r"\bos\.(remove|unlink|rmdir|rename|replace|makedirs)\s*\(|"
            r"\bfs\.(writeFile|writeFileSync|appendFile|appendFileSync|unlink|unlinkSync|rm|rmSync|rmdir|rename|mkdirSync)\b|"
            r"\b(writeFileSync|appendFileSync|unlinkSync|rmSync)\s*\(|"
            r"\btee\s+)",
        ),
    ),
    (
        "inline shell wrapper",
        re.compile(r"\b(sh|bash|zsh|cmd|powershell|pwsh)\s+(-[A-Za-z]*c|-Command|/c|-EncodedCommand|-enc)\b", re.IGNORECASE),
    ),
    (
        "dynamic code execution",
        re.compile(r"\b(eval|exec|os\.system|subprocess\.(run|Popen|call)|new\s+Function)\b"),
    ),
    (
        "environment secret reference",
        re.compile(r"(\$[A-Z_]*(KEY|TOKEN|SECRET|PASS|CRED)|%[A-Z_]*(KEY|TOKEN|SECRET|PASS|CRED)%)", re.IGNORECASE),
    ),
]
PYTHON_EXE_RE = re.compile(r"^(python(\d+(\.\d+)*)?|py)$", re.IGNORECASE)
JS_EXE_RE = re.compile(r"^(node|nodejs|deno|bun)$", re.IGNORECASE)
SCRIPT_INLINE_RE = re.compile(r"^(ruby|perl|php)$", re.IGNORECASE)


def _inline_exec_finding(cmd: list[Any]) -> str | None:
    if not cmd:
        return None
    # Unwrap `env [VAR=val ...] <exe> ...` so env cannot smuggle -c/-e.
    argv = [str(x) for x in cmd]
    while argv and Path(argv[0]).name.lower() in ("env", "env.exe"):
        argv = argv[1:]
        while argv and (argv[0].startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", argv[0])):
            argv = argv[1:]
    if not argv:
        return None
    cmd = argv
    exe = Path(str(cmd[0])).name.lower()
    if exe.endswith(".exe"):
        exe = exe[:-4]
    args = [str(x) for x in cmd[1:]]
    if PYTHON_EXE_RE.match(exe) and any(re.match(r"^-[A-Za-z]*c", a) for a in args):
        return "inline Python execution (-c); move logic into a reviewable script file"
    if JS_EXE_RE.match(exe) and any(
        a in ("-e", "--eval", "-p", "--print") or a.startswith("--eval=")
        or re.match(r"^-[A-Za-z]*[ep]$", a) for a in args
    ):
        return "inline JS/TS runtime execution (-e/--eval/-p); move logic into a reviewable script file"
    if exe == "deno" and args and args[0] == "eval":
        return "inline Deno eval execution; move logic into a reviewable script file"
    if SCRIPT_INLINE_RE.match(exe) and any(a in ("-e", "-r") for a in args):
        return f"inline {exe} one-liner execution; move logic into a reviewable script file"
    return None


def _inspect_entry(file_name: str, key: str, entry: dict[str, Any], cmd_key: str = "cmd") -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if entry.get("configured") is False:
        findings.append({
            "source": f"{file_name}:{key}",
            "severity": "info",
            "issue": "starter template has configured=false (must configure before running)",
            "command": format_cmd(entry.get(cmd_key, "")),
            "shell": bool(entry.get("shell", False)),
        })
        return findings

    cmd = entry.get(cmd_key)
    entry_shell = bool(entry.get("shell", False))
    rendered = format_cmd(cmd) if cmd is not None else ""
    base = {"source": f"{file_name}:{key}", "command": rendered, "shell": entry_shell}

    if isinstance(cmd, str):
        msg = "string command (shell execution risk; prefer argv list)" if entry_shell else "string command without shell=true (blocked by default)"
        findings.append({**base, "severity": "high", "issue": msg})
        if SHELL_META_RE.search(cmd):
            findings.append({**base, "severity": "high", "issue": "contains shell metacharacters (pipes, chaining, redirection, or command substitution)"})
    elif entry_shell:
        findings.append({**base, "severity": "high", "issue": "entry sets shell=true"})
    elif not isinstance(cmd, list) or not cmd:
        findings.append({**base, "severity": "high", "issue": "missing or invalid command (expected non-empty argv list)"})

    if isinstance(cmd, list):
        inline_issue = _inline_exec_finding(cmd)
        if inline_issue:
            findings.append({**base, "severity": "high", "issue": inline_issue})
        for tok in cmd:
            s = str(tok)
            if ".." in Path(s).parts and not s.startswith("--"):
                findings.append({**base, "severity": "medium", "issue": f"argument traverses parent directory: {s!r}"})

    # Also catch string commands wrapping `python3 -c` or `node -e`.
    if isinstance(cmd, str):
        if re.search(r"\b(python3?|py)\s+-c\b", cmd, re.IGNORECASE):
            findings.append({**base, "severity": "high", "issue": "inline Python execution (-c) inside string command"})
        if re.search(r"\b(node|nodejs|deno|bun)\s+(-e|--eval|-p|--print)\b", cmd, re.IGNORECASE):
            findings.append({**base, "severity": "high", "issue": "inline JS/TS runtime execution (-e/--eval/-p) inside string command"})

    for label, rx in SUSPICIOUS_CMD_RULES:
        if rx.search(rendered):
            findings.append({**base, "severity": "high", "issue": f"suspicious pattern: {label}"})
    return findings


def audit_commands(root: Path) -> list[dict[str, Any]]:
    dre_dir = root / DRE_DIR
    findings: list[dict[str, Any]] = []
    cmds_path = dre_dir / "commands.json"
    if cmds_path.is_file():
        for name, entry in read_json(cmds_path).items():
            if isinstance(entry, dict):
                findings.extend(_inspect_entry("commands.json", name, entry, cmd_key="cmd"))
    for plan_name in ("benchmark.json", "structure.json"):
        p = dre_dir / plan_name
        if p.is_file():
            entry = read_json(p)
            if isinstance(entry, dict):
                findings.extend(_inspect_entry(plan_name, "command", entry, cmd_key="command"))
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
    elif not findings:
        print("AUDIT-COMMANDS PASS: all configured commands use clean argv lists with no flagged patterns")
    else:
        print(f"AUDIT-COMMANDS: {len(findings)} finding(s) ({len(high)} medium/high)")
        for f in findings:
            print(f"  - [{f['severity'].upper()}] {f['source']}: {f['issue']}  ({f['command'][:120]})")
        if args.strict and high:
            print("  fix: replace inline -c/-e, shell=true, network, or file-write one-liners with reviewable argv scripts.")
    return 1 if (args.strict and high) else 0


def cmd_run(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    commands = read_json(root / DRE_DIR / "commands.json")
    entry = commands.get(args.name)
    if not entry or "cmd" not in entry:
        avail = ", ".join(sorted(commands)) or "(none)"
        print_teaching_error(
            f"command {args.name!r} not configured in .dre/commands.json",
            f"available configured commands: {avail}.",
            f"add {args.name!r} as an argv list in .dre/commands.json, or run 'dre.py next'.",
        )
        return 2
    if entry.get("configured") is False:
        print_teaching_error(
            f"command {args.name!r} is still an unconfigured starter template (configured: false)",
            "DRE refuses to silently pass placeholder commands before real checks are wired.",
            "edit .dre/commands.json with a real argv command and set \"configured\": true (or run 'dre.py doctor').",
        )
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
        print(str(exc), file=sys.stderr)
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
        "starter": bool(entry.get("starter", False)),
        "log": log_path.relative_to(root).as_posix(),
        "log_sha256": sha256_file(log_path),
        "timestamp": now_iso(),
    }
    write_json(results_path, results)
    tag = "PASS" if cp.returncode == 0 else "FAIL"
    print(f"RUN {args.name}: {tag} (exit={cp.returncode}, shell={shell_used}, {elapsed}s) -> {results[args.name]['log']}")
    if cp.returncode != 0:
        print(f"  next: inspect {results[args.name]['log']} to diagnose why {args.name} exited {cp.returncode}.")
    return 0 if cp.returncode == 0 else 1

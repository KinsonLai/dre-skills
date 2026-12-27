"""Practicality helpers: doctor diagnostics and single-next-command guidance."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from .common import DRE_DIR, expand_paths, find_root, git_info, load_config, read_json, read_jsonl, sha256_file
from .firewall import check_firewall
from .safety import audit_commands
from .verify import TIER_POLICY, verify_bundle_freshness


def _add(checks: list[dict[str, Any]], name: str, status: str, detail: str, next_cmd: str | None = None, reason: str | None = None) -> None:
    item: dict[str, Any] = {"name": name, "status": status, "detail": detail}
    if next_cmd:
        item["next_cmd"] = next_cmd
        item["reason"] = reason or detail
    checks.append(item)


def _check_runtime(checks: list[dict[str, Any]]) -> None:
    py_ok = sys.version_info >= (3, 10)
    _add(checks, "python", "pass" if py_ok else "fail", f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    node_bin = shutil.which("node")
    _add(checks, "node", "pass" if node_bin else "info", node_bin or "not found (optional; needed for JS/TS starter harness)")
    git_bin = shutil.which("git")
    _add(checks, "git", "pass" if git_bin else "warn", git_bin or "not found (branch isolation & git diff disabled)")


def _check_setup(root: Path, cfg: dict[str, Any], checks: list[dict[str, Any]]) -> None:
    dre_dir = root / DRE_DIR
    branch = git_info(root)["branch"]
    if branch in ("main", "master"):
        _add(checks, "branch", "warn", f"on default branch {branch!r}", f"git checkout -b dre/{cfg['name']}", "isolate rescue edits off main/master")
    else:
        _add(checks, "branch", "pass", branch or "no-git")
    arch_path = dre_dir / "archive.json"
    if not arch_path.is_file():
        _add(checks, "archive", "fail", "old_paths not archived yet", "dre.py archive", "seal a SHA256 tar.gz backup before changing code")
    else:
        arch = read_json(arch_path)
        ap = root / arch.get("archive_path", "")
        ok_arch = ap.is_file() and sha256_file(ap) == arch.get("sha256")
        _add(checks, "archive", "pass" if ok_arch else "fail", "sealed & valid" if ok_arch else "archive missing or SHA256 mismatch", None if ok_arch else "dre.py archive", "restore a verified old-core snapshot")
    high = [f for f in audit_commands(root) if f["severity"] in ("high", "medium")]
    _add(checks, "audit-commands", "pass" if not high else "fail", f"{len(high)} medium/high finding(s)", None if not high else "dre.py audit-commands --strict", "review flagged inline/network/file-write/shell commands")
    cmds = read_json(dre_dir / "commands.json") if (dre_dir / "commands.json").is_file() else {}
    unconf = [k for k, v in cmds.items() if isinstance(v, dict) and v.get("configured") is False]
    starters = [k for k, v in cmds.items() if isinstance(v, dict) and v.get("starter") is True]
    if unconf:
        _add(checks, "commands", "fail", f"unconfigured: {', '.join(unconf)}", "edit .dre/commands.json", "wire real argv commands and set configured: true")
    elif starters:
        oracle_f = ".dre/starter/oracle.mjs" if cfg.get("stack", {}).get("primary_language") in ("javascript", "typescript") else ".dre/starter/oracle.py"
        _add(checks, "commands", "warn", f"starter smoke checks active ({', '.join(starters)})", f"edit CUSTOM_CASES in {oracle_f}", "add 3-5 real calls & expected outputs, then remove \"starter\": true")
    else:
        _add(checks, "commands", "pass", f"{len(cmds)} configured command(s)")


def _check_gates(root: Path, cfg: dict[str, Any], checks: list[dict[str, Any]]) -> None:
    dre_dir = root / DRE_DIR
    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    for req in ("baseline_old", "negative_control", "baseline_new", "differential"):
        rec = results.get(req) or {}
        ok = bool(rec.get("passed"))
        _add(checks, req, "pass" if ok else "fail", f"exit=0 ({rec.get('timestamp', '')})" if ok else "not passed yet", None if ok else f"dre.py run {req}", f"execute {req} and verify its log")
    if not expand_paths(root, cfg["core"]["new_paths"]):
        _add(checks, "new_core", "fail", f"no files under {cfg['core']['new_paths']}", f"create {cfg['core']['new_paths'][0]}", "build the reconstructed module behind the firewall")
    else:
        fw_ok, fw_errs = check_firewall(root, cfg)
        _add(checks, "firewall", "pass" if fw_ok else "fail", "clean" if fw_ok else f"{len(fw_errs)} hit(s)", None if fw_ok else "dre.py firewall", "remove forbidden imports/patterns from core.new_paths")
    ledger = read_jsonl(dre_dir / "ledger.jsonl")
    open_k = [r.get("id") for r in ledger if r.get("status") == "open"]
    _add(checks, "ledger", "pass" if not open_k else "fail", f"{len(ledger)} closed item(s)" if not open_k else f"{len(open_k)} open item(s): {', '.join(str(x) for x in open_k[:5])}", None if not open_k else "update .dre/ledger.jsonl", "verify open K-xxx rules and mark covered/retired/approved-change")
    conf = read_json(dre_dir / "conformance.json") if (dre_dir / "conformance.json").is_file() else {}
    conf_ok = bool(conf.get("discrepancies_triaged")) and int(conf.get("unexplained_discrepancies", 1)) == 0
    _add(checks, "conformance", "pass" if conf_ok else "fail", "triaged (0 unexplained)" if conf_ok else "discrepancies not triaged", None if conf_ok else "update .dre/conformance.json", "triage differential diffs so unexplained_discrepancies == 0")


def _check_tier_and_proof(root: Path, cfg: dict[str, Any], checks: list[dict[str, Any]]) -> None:
    dre_dir = root / DRE_DIR
    tier = cfg.get("tier", "lite")
    policy = TIER_POLICY.get(tier, TIER_POLICY["lite"])
    for key, fname, cmd_str, why in (
        ("require_structure", "structure-result.json", "dre.py structure", f"tier={tier} requires passing structure metrics"),
        ("require_extension", "extension-result.json", "dre.py extension", f"tier={tier} requires verified extension drill"),
        ("require_benchmark", "benchmark-result.json", "dre.py bench", "strict tier requires interleaved benchmark passing CI95 < 1.0"),
    ):
        if policy[key]:
            rp = dre_dir / fname
            ok = rp.is_file() and bool(read_json(rp).get("passed"))
            _add(checks, key.replace("require_", ""), "pass" if ok else "fail", "passed" if ok else "not passed", None if ok else cmd_str, why)
    fresh, _errs, proof = verify_bundle_freshness(root)
    if not fresh or not proof or proof.get("verdict") not in policy["accepted_verdicts"]:
        _add(checks, "proof", "fail", proof.get("verdict") if proof else "missing", "dre.py proof", f"seal fresh proof bundle for tier={tier}")
        return
    _add(checks, "proof", "pass", f"{proof['verdict']} ({proof['bundle_sha256'][:12]}...)")
    v_path = dre_dir / "verifier.json"
    signed = v_path.is_file() and read_json(v_path).get("bundle_sha256") == proof.get("bundle_sha256")
    _add(checks, "verify", "pass" if signed else "fail", f"signed by {read_json(v_path).get('by')}" if signed else "unsigned", None if signed else "dre.py pack-verifier --out /tmp/dre-verify-packet --force", "pack clean copy for independent verifier sign-off")


def diagnose_workspace(root: Path | None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    checks: list[dict[str, Any]] = []
    _check_runtime(checks)
    if root is None or not (root / DRE_DIR / "config.json").is_file():
        cmd = "python3 skills/dre/scripts/dre.py quickstart <path/to/messy-module>"
        _add(checks, "workspace", "warn", "no .dre/config.json found", cmd, "initialize a workspace with a runnable starter harness")
        return checks, {"command": cmd, "reason": "No DRE workspace found here yet."}
    cfg = load_config(root)
    _check_setup(root, cfg, checks)
    _check_gates(root, cfg, checks)
    _check_tier_and_proof(root, cfg, checks)
    first = next((c for c in checks if c["status"] == "fail" and c.get("next_cmd")), None)
    if first is None:
        first = next((c for c in checks if c["status"] == "warn" and c.get("next_cmd")), None)
    if first is None:
        return checks, {"command": "dre.py check-proof", "reason": "All gates look green — run check-proof to confirm end-to-end integrity."}
    return checks, {"command": first["next_cmd"], "reason": first["reason"]}


def _try_find_root(explicit: str | None) -> Path | None:
    try:
        return find_root(explicit)
    except SystemExit:
        return None


def cmd_doctor(args: argparse.Namespace) -> int:
    root = _try_find_root(args.root)
    checks, nxt = diagnose_workspace(root)
    if args.json:
        print(json.dumps({"checks": checks, "next": nxt}, indent=2))
        return 0
    print(f"DRE doctor ({root or 'no workspace'}):")
    for c in checks:
        print(f"  [{c['status'].upper():4s}] {c['name']}: {c['detail']}")
    print(f"NEXT: {nxt['command']}")
    print(f"  why: {nxt['reason']}")
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    _checks, nxt = diagnose_workspace(_try_find_root(args.root))
    if args.json:
        print(json.dumps(nxt, indent=2))
        return 0
    print(f"NEXT: {nxt['command']}")
    print(f"  why: {nxt['reason']}")
    return 0

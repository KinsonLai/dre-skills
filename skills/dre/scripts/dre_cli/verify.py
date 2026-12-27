"""Tier-aware proof sealing, negative-control check, rerun-log content validation, pack-verifier & verify."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .common import (
    DRE_DIR,
    SKIP_DIRS,
    CommandSafetyError,
    find_root,
    format_cmd,
    load_config,
    now_iso,
    parse_last_json,
    print_teaching_error,
    read_json,
    read_jsonl,
    run_cmd,
    sha256_bytes,
    sha256_file,
    canonical_json,
    write_json,
)
from .firewall import _git_base_manifest, check_firewall, evaluate_blast_radius
from .measure import eval_extension, run_benchmark, run_structure
from .packet import cmd_pack_verifier, is_secret_path, source_manifest  # noqa: F401  (cmd_pack_verifier re-exported for cli.py)
from .safety import audit_commands

TIER_POLICY: dict[str, dict[str, Any]] = {
    "lite": {
        "pass_verdict": "lite_pass",
        "accepted_verdicts": ("lite_pass", "standard_pass", "strictly_better"),
        "require_structure": False,
        "require_extension": False,
        "require_benchmark": False,
        "require_rerun_log": True,
    },
    "standard": {
        "pass_verdict": "standard_pass",
        "accepted_verdicts": ("standard_pass", "strictly_better"),
        "require_structure": True,
        "require_extension": True,
        "require_benchmark": False,
        "require_rerun_log": True,
    },
    "strict": {
        "pass_verdict": "strictly_better",
        "accepted_verdicts": ("strictly_better",),
        "require_structure": True,
        "require_extension": True,
        "require_benchmark": True,
        "require_rerun_log": True,
    },
}


REQUIRED_BEHAVIOR_COMMANDS = ("baseline_old", "baseline_new", "differential", "negative_control")

def _rerun_required_commands(root: Path, allow_shell: bool, blockers: list[str]) -> None:
    """Re-execute required behavior commands at proof time.

    Recorded results.json/logs are never trusted as proof input: a fabricated
    log with a matching hash cannot substitute for a real oracle run, because
    proof itself runs the configured commands now and seals those fresh logs.
    """
    cmds_path = root / DRE_DIR / "commands.json"
    commands = read_json(cmds_path) if cmds_path.is_file() else {}
    results_path = root / DRE_DIR / "results.json"
    results = read_json(results_path) if results_path.is_file() else {}
    def _run_one(name: str) -> tuple[str, Any, bool, float] | tuple[str, None, str, float]:
        entry = commands[name]
        t0 = time.monotonic()
        try:
            cp, shell_used = run_cmd(
                entry["cmd"], root,
                timeout=int(entry.get("timeout", 300)),
                allow_shell=allow_shell,
                entry_shell=bool(entry.get("shell", False)),
            )
            return name, cp, shell_used, round(time.monotonic() - t0, 3)
        except CommandSafetyError as exc:
            return name, None, f"refused at proof time: {exc}", 0.0
        except (OSError, subprocess.SubprocessError) as exc:
            return name, None, f"could not execute at proof time: {exc}", 0.0

    runnable: list[str] = []
    for name in REQUIRED_BEHAVIOR_COMMANDS:
        entry = commands.get(name)
        if not isinstance(entry, dict) or "cmd" not in entry or entry.get("configured") is False:
            blockers.append(
                f"required command {name!r} is not configured in .dre/commands.json; "
                "proof re-executes it and recorded logs cannot substitute for a real run"
            )
            results.pop(name, None)
        else:
            runnable.append(name)
    # Independent checks: run concurrently so proof-time re-execution stays cheap.
    with ThreadPoolExecutor(max_workers=max(1, len(runnable))) as pool:
        outcomes = list(pool.map(_run_one, runnable))
    for name, cp, shell_used, elapsed in outcomes:
        entry = commands[name]
        if cp is None:
            blockers.append(f"required command {name!r} {shell_used}")
            results.pop(name, None)
            continue
        log_path = root / DRE_DIR / "evidence" / f"{name}-proof-{int(time.time() * 1000)}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            f"$ {format_cmd(entry['cmd'])}\n"
            f"shell={shell_used}  exit={cp.returncode}  elapsed_s={elapsed}  rerun_at_proof=true\n"
            f"--- stdout ---\n{cp.stdout}\n--- stderr ---\n{cp.stderr}\n",
            encoding="utf-8",
        )
        results[name] = {
            "passed": cp.returncode == 0,
            "exit_code": cp.returncode,
            "elapsed_s": elapsed,
            "shell_used": shell_used,
            "starter": bool(entry.get("starter", False)),
            "log": log_path.relative_to(root).as_posix(),
            "log_sha256": sha256_file(log_path),
            "timestamp": now_iso(),
            "rerun_at_proof": True,
        }
    write_json(results_path, results)


def _extract_stdout_section(log_text: str) -> str:
    if "--- stdout ---\n" in log_text:
        after = log_text.split("--- stdout ---\n", 1)[1]
        return after.split("\n--- stderr ---", 1)[0] if "\n--- stderr ---" in after else after
    return log_text


def _negative_control_rejection_reason(nc: dict[str, Any]) -> str | None:
    kind = str(nc.get("mutation_kind") or "").strip().lower()
    if kind in ("starter_smoke", "syntax", "parse", "magic_string") or kind.startswith("starter_"):
        return f"negative_control mutation_kind={kind!r} is not a semantic domain mutation (add real domain assertions to CUSTOM_CASES)"
    if nc.get("semantic_domain_mutation") is False:
        return "negative_control reports semantic_domain_mutation=false (starter smoke or syntax-only check cannot certify proof)"
    failing = nc.get("failing_cases")
    if isinstance(failing, list):
        bad_cases = [str(x) for x in failing if str(x).strip().lower().startswith("starter_smoke")]
        if bad_cases:
            return f"negative_control failing_cases contains unedited starter smoke evidence ({bad_cases}); replace with a semantic domain mutation"
    summary_low = str(nc.get("summary") or "").lower()
    if "starter_smoke" in summary_low or "starter smoke only" in summary_low or "replace with domain-rule mutation" in summary_low:
        return "negative_control summary indicates starter-smoke check rather than a semantic domain mutation"
    return None


def _validate_negative_control_result(root: Path, results: dict[str, Any]) -> tuple[bool, dict[str, Any] | None, str | None]:
    rec = results.get("negative_control")
    if not rec:
        return False, None, "negative_control has not been executed (run 'dre.py run negative_control')"
    if not rec.get("passed") or rec.get("exit_code") != 0:
        return False, None, f"negative_control command did not pass (exit_code={rec.get('exit_code')})"
    log_rel = rec.get("log")
    lp = root / log_rel if log_rel else None
    if not lp or not lp.is_file():
        return False, None, f"negative_control log missing: {log_rel}"
    if sha256_file(lp) != rec.get("log_sha256"):
        return False, None, f"negative_control log SHA256 mismatch: {log_rel}"
    try:
        payload = parse_last_json(_extract_stdout_section(lp.read_text(encoding="utf-8")))
    except (ValueError, Exception):
        return False, None, (
            "negative_control log must end with JSON proving the oracle failed on mutation "
            "(mutation_detected=true, baseline_exit_code=0, mutated_exit_code!=0, oracle_command)"
        )
    if payload.get("mutation_detected") is not True:
        return False, None, "negative_control JSON does not confirm mutation_detected=true"
    base_rc, mut_rc = payload.get("baseline_exit_code"), payload.get("mutated_exit_code")
    if type(base_rc) is not int or base_rc != 0:
        return False, None, f"negative_control baseline_exit_code must be 0, got {base_rc!r}"
    if type(mut_rc) is not int or mut_rc == 0:
        return False, None, f"negative_control mutated_exit_code must be non-zero, got {mut_rc!r}"
    ocmd = payload.get("oracle_command")
    if not ocmd or not isinstance(ocmd, (list, str)):
        return False, None, "negative_control JSON missing oracle_command"
    reject_reason = _negative_control_rejection_reason(payload)
    if reject_reason:
        return False, None, reject_reason
    out: dict[str, Any] = {
        "mutation_detected": True,
        "baseline_exit_code": base_rc,
        "mutated_exit_code": mut_rc,
        "oracle_command": ocmd,
        "failing_cases": payload.get("failing_cases", []),
        "summary": payload.get("summary", ""),
        "log": log_rel,
        "log_sha256": rec["log_sha256"],
    }
    if "mutation_kind" in payload:
        out["mutation_kind"] = payload["mutation_kind"]
    if "semantic_domain_mutation" in payload:
        out["semantic_domain_mutation"] = payload["semantic_domain_mutation"]
    return True, out, None


def _collect_evidence(root: Path) -> list[dict[str, Any]]:
    dre_dir = root / DRE_DIR
    names = (
        "ledger.jsonl", "archive.json", "commands.json", "results.json",
        "conformance.json", "benchmark.json", "benchmark-result.json",
        "structure.json", "structure-result.json", "extension.json", "extension-result.json",
    )
    candidates = [dre_dir / n for n in names if (dre_dir / n).is_file()]
    snap = dre_dir / "evidence" / "config-at-proof.json"
    if snap.is_file():
        candidates.append(snap)
    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    candidates.extend(root / info["log"] for info in results.values() if info.get("log") and (root / info["log"]).is_file())
    if (dre_dir / "archive.json").is_file():
        ap = read_json(dre_dir / "archive.json").get("archive_path")
        if ap and (root / ap).is_file():
            candidates.append(root / ap)
    if (dre_dir / "extension.json").is_file():
        for d in read_json(dre_dir / "extension.json").get("drills") or []:
            if d.get("evidence") and (root / d["evidence"]).is_file():
                candidates.append(root / d["evidence"])
    return [
        {"path": p.relative_to(root).as_posix(), "sha256": sha256_file(p), "bytes": p.stat().st_size}
        for p in sorted({p.resolve() for p in candidates})
    ]


def compute_bundle_sha(proof: dict[str, Any]) -> str:
    return sha256_bytes(canonical_json({k: v for k, v in proof.items() if k != "bundle_sha256"}))


def _load_or_run_plan(root: Path, filename: str, runner: Any, no_rerun: bool, allow_shell: bool, required: bool, blockers: list[str], label: str) -> tuple[bool, dict[str, Any], bool]:
    plan_path = root / DRE_DIR / filename
    if not plan_path.is_file():
        return (False, {"passed": False, "metrics": {}, "skipped": not required}, False)
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        return (False, {"passed": False, "metrics": {}, "skipped": not required, "configured": False}, False)
    if no_rerun:
        res_name = filename.replace(".json", "-result.json")
        res = read_json(root / DRE_DIR / res_name) if (root / DRE_DIR / res_name).is_file() else {"passed": False, "metrics": {}}
        return bool(res.get("passed")), res, True
    try:
        ok, res = runner(root, allow_shell=allow_shell)
        return ok, res, True
    except (CommandSafetyError, RuntimeError) as exc:
        if required:
            blockers.append(f"{label} error: {exc}")
        return False, {"passed": False, "metrics": {}, "error": str(exc)}, True


def _check_starter_markers(root: Path, blockers: list[str]) -> list[str]:
    starter_items: list[str] = []
    cmds_path = root / DRE_DIR / "commands.json"
    if cmds_path.is_file():
        for name, entry in read_json(cmds_path).items():
            if isinstance(entry, dict) and entry.get("starter") is True:
                starter_items.append(f"commands.json:{name}")
    for fname in ("benchmark.json", "structure.json"):
        p = root / DRE_DIR / fname
        if p.is_file() and read_json(p).get("starter") is True:
            starter_items.append(fname)
    if starter_items:
        blockers.append(
            f"uncustomized starter checks remain ({', '.join(starter_items)}); "
            "fill CUSTOM_CASES in .dre/starter/oracle.* and remove \"starter\": true"
        )
    return starter_items


def _check_behavior_gates(root: Path, cfg: dict[str, Any], results: dict[str, Any], blockers: list[str]) -> tuple[bool, dict[str, Any] | None]:
    fw_ok, fw_errs = check_firewall(root, cfg)
    if not fw_ok:
        blockers.extend([f"firewall: {e}" for e in fw_errs[:5]])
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
    arch_path = root / DRE_DIR / "archive.json"
    if not arch_path.is_file():
        blockers.append("missing archive.json (run 'dre.py archive')")
    else:
        arch = read_json(arch_path)
        ap = root / arch.get("archive_path", "")
        if not ap.is_file() or sha256_file(ap) != arch.get("sha256"):
            blockers.append("archive tar missing or SHA256 mismatch")
    conf = read_json(root / DRE_DIR / "conformance.json") if (root / DRE_DIR / "conformance.json").is_file() else {}
    if not conf.get("discrepancies_triaged") or int(conf.get("unexplained_discrepancies", 1)) != 0:
        blockers.append("conformance not triaged or unexplained_discrepancies != 0")
    return fw_ok, neg_summary


def cmd_proof(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    dre_dir = root / DRE_DIR
    cfg = load_config(root)
    tier = cfg.get("tier", "lite")
    policy = TIER_POLICY.get(tier, TIER_POLICY["lite"])
    blockers: list[str] = []

    starter_items = _check_starter_markers(root, blockers)
    # Audit BEFORE executing anything: a flagged command must never run
    # at proof time, not merely block the seal after its side effects.
    audit_findings = [f for f in audit_commands(root) if f["severity"] in ("high", "medium")]
    audit_blocked = bool(audit_findings)
    if audit_blocked:
        blockers.append(
            "audit-commands: "
            + "; ".join(f"{f['source']}: {f['issue']}" for f in audit_findings[:5])
            + " (flagged commands were NOT executed; fix configured commands and re-run proof)"
        )
    if audit_blocked:
        b_ok, b_res, b_enabled = False, {"passed": False, "metrics": {}, "skipped": "audit-blocked"}, False
        s_ok, s_res, s_enabled = False, {"passed": False, "metrics": {}, "skipped": "audit-blocked"}, False
        e_ok, e_res, e_enabled = False, {"passed": False, "blockers": ["audit-blocked"], "drills": []}, False
    else:
        b_ok, b_res, b_enabled = _load_or_run_plan(root, "benchmark.json", run_benchmark, args.no_rerun, args.allow_shell, policy["require_benchmark"], blockers, "benchmark")
        s_ok, s_res, s_enabled = _load_or_run_plan(root, "structure.json", run_structure, args.no_rerun, args.allow_shell, policy["require_structure"], blockers, "structure")
        ext_path = dre_dir / "extension.json"
        if ext_path.is_file() and read_json(ext_path).get("configured") is not False:
            e_ok, e_res = eval_extension(root, cfg)
            e_enabled = True
        else:
            e_ok, e_res, e_enabled = False, {"passed": False, "blockers": ["missing or unconfigured extension.json"], "drills": []}, False
        _rerun_required_commands(root, args.allow_shell, blockers)
    results = read_json(dre_dir / "results.json") if (dre_dir / "results.json").is_file() else {}
    fw_ok, neg_summary = _check_behavior_gates(root, cfg, results, blockers)
    ledger = read_jsonl(dre_dir / "ledger.jsonl")
    open_k = [r.get("id") for r in ledger if r.get("status") == "open"]
    if open_k:
        blockers.append(f"open ledger items: {open_k}")

    br_record: dict[str, Any] | None = None
    base_ref = cfg.get("blast_radius_base", "HEAD")
    try:
        br_ok, br_changed, br_violations, br_src = evaluate_blast_radius(root, cfg, base=base_ref)
        br_record = {"source": br_src, "base_ref": base_ref, "changed_files": br_changed, "violations": br_violations, "passed": br_ok}
        if (root / ".git").exists():
            manifest = _git_base_manifest(root, base_ref)
            br_record.update({"base_commit": manifest["base_commit"], "base_manifest_sha256": manifest["base_manifest_sha256"]})
        elif (dre_dir / "blast-radius-snapshot.json").is_file():
            snap = read_json(dre_dir / "blast-radius-snapshot.json")
            br_record["base_manifest_sha256"] = snap.get("base_manifest_sha256")
        if cfg.get("mode") == "partial" and not br_ok:
            blockers.append(f"blast_radius: leaked outside allowed_paths: {br_violations}")
    except (ValueError, RuntimeError) as exc:
        # Partial mode fails closed: no .git and no snapshot means there is
        # no evidence edits stayed inside allowed_paths, so proof must not pass.
        if cfg.get("mode") == "partial":
            blockers.append(f"blast_radius: {exc} (partial mode fails closed without git or snapshot evidence)")

    # Tier contract: metrics only gate the tiers that require them.
    # On lite, configured benchmark/structure/extension results are
    # recorded in the bundle as information; a worse optional metric
    # does not block lite_pass (behavior + oracle + firewall gate lite).
    if policy["require_benchmark"] and not b_ok:
        blockers.append("speed benchmark did not pass")
    elif policy["require_benchmark"] and b_enabled and any(m.get("classification") == "worse" for m in (b_res.get("metrics") or {}).values()):
        blockers.append("speed benchmark regressed (classification=worse)")
    if policy["require_structure"] and not s_ok:
        blockers.append("cleanliness structure check did not pass")
    elif policy["require_structure"] and s_enabled and any(m.get("classification") == "worse" for m in (s_res.get("metrics") or {}).values()):
        blockers.append("structure metric regressed (classification=worse)")
    if policy["require_extension"] and not e_ok:
        blockers.extend([f"extension: {x}" for x in e_res.get("blockers", ["failed"])])

    shell_commands = sorted(n for n, rec in results.items() if isinstance(rec, dict) and rec.get("shell_used"))
    if b_res.get("shell_used"):
        shell_commands.append("benchmark")
    if s_res.get("shell_used"):
        shell_commands.append("structure")

    write_json(dre_dir / "evidence" / "config-at-proof.json", cfg)
    evidence = _collect_evidence(root)
    manifest = source_manifest(root, cfg)
    verdict = policy["pass_verdict"] if not blockers else "not_yet"
    proof: dict[str, Any] = {
        "created_at": now_iso(),
        "name": cfg["name"],
        "mode": cfg["mode"],
        "tier": tier,
        "verdict": verdict,
        "blockers": blockers,
        "tier_requirements": {"benchmark_required": policy["require_benchmark"], "structure_required": policy["require_structure"], "extension_required": policy["require_extension"], "rerun_log_required": policy["require_rerun_log"]},
        "starter_items": starter_items,
        "behavior": {"baseline_old": bool(results.get("baseline_old", {}).get("passed")), "baseline_new": bool(results.get("baseline_new", {}).get("passed")), "differential": bool(results.get("differential", {}).get("passed")), "negative_control": neg_summary, "firewall_clean": fw_ok},
        "knowledge": {"total": len(ledger), "open": len(open_k)},
        "command_safety": {"shell_used_commands": shell_commands, "audit_high_or_medium": len(audit_findings), "audit_blocked_execution": audit_blocked},
        "speed": {"passed": b_ok, "enabled": b_enabled, "metrics": b_res.get("metrics", {})},
        "cleanliness": {"passed": s_ok, "enabled": s_enabled, "metrics": s_res.get("metrics", {})},
        "extensibility": {"passed": e_ok, "enabled": e_enabled, "drills": e_res.get("drills", [])},
        "evidence": evidence,
        "config_sha256": sha256_bytes(canonical_json(cfg)),
        "source_manifest": manifest,
        "source_manifest_sha256": sha256_bytes(canonical_json(manifest)),
        "honest_limits": (
            "Local proof re-executes the configured commands and hash-binds the exact "
            "tree + evidence at seal time. It cannot prove the verifier is a distinct "
            "human/agent, that configured commands are meaningful, or that colluding "
            "parties did not fabricate the workspace; independence is attested, not proven."
        ),
    }
    if br_record is not None:
        proof["blast_radius"] = br_record
    proof["bundle_sha256"] = compute_bundle_sha(proof)
    write_json(dre_dir / "proof.json", proof)
    print(f"PROOF {verdict.upper()} (tier={tier}): bundle_sha256={proof['bundle_sha256']}  evidence_files={len(evidence)}")
    for b in blockers:
        print(f"  blocker: {b}")
    return 0 if verdict != "not_yet" else 1


def verify_bundle_freshness(root: Path) -> tuple[bool, list[str], dict[str, Any] | None]:
    proof_path = root / DRE_DIR / "proof.json"
    if not proof_path.is_file():
        return False, ["missing .dre/proof.json (run 'dre.py proof')"], None
    proof = read_json(proof_path)
    errors: list[str] = []
    if proof.get("bundle_sha256") != compute_bundle_sha(proof):
        errors.append("proof.json bundle_sha256 mismatch (proof file was modified)")
    for item in proof.get("evidence") or []:
        p = root / item["path"]
        if not p.is_file():
            errors.append(f"evidence missing: {item['path']}")
        elif p.stat().st_size != item["bytes"] or sha256_file(p) != item["sha256"]:
            errors.append(f"evidence modified/stale: {item['path']}")
    # Config (verifier/tier/mode/commands scope) is sealed at proof time:
    # any post-proof config edit — e.g. swapping owners.verifier — fails.
    sealed_cfg_sha = proof.get("config_sha256")
    if not sealed_cfg_sha:
        errors.append("proof lacks config_sha256 binding .dre/config.json (re-run 'dre.py proof')")
    else:
        cfg_path = root / DRE_DIR / "config.json"
        if not cfg_path.is_file():
            errors.append("missing .dre/config.json (sealed config cannot be checked)")
        else:
            try:
                live_cfg = read_json(cfg_path)
            except (ValueError, OSError) as exc:
                errors.append(f".dre/config.json unreadable: {exc}")
                live_cfg = None
            if live_cfg is not None and sha256_bytes(canonical_json(live_cfg)) != sealed_cfg_sha:
                errors.append("config.json modified after proof was sealed (verifier/tier/commands scope is sealed; re-run 'dre.py proof')")
            snap_path = root / DRE_DIR / "evidence" / "config-at-proof.json"
            if snap_path.is_file():
                try:
                    snap_cfg = read_json(snap_path)
                except (ValueError, OSError):
                    snap_cfg = None
                if snap_cfg is not None and sha256_bytes(canonical_json(snap_cfg)) != sealed_cfg_sha:
                    errors.append("evidence/config-at-proof.json does not match sealed config_sha256")
    sealed = proof.get("source_manifest")
    if not isinstance(sealed, list) or not sealed:
        errors.append("proof lacks source_manifest binding code/oracle/tests (re-run 'dre.py proof')")
    else:
        if proof.get("source_manifest_sha256") != sha256_bytes(canonical_json(sealed)):
            errors.append("source_manifest_sha256 mismatch (proof file was modified)")
        _cfg_for_manifest = None
        _cfg_path = root / DRE_DIR / "config.json"
        if _cfg_path.is_file():
            try:
                _cfg_for_manifest = read_json(_cfg_path)
            except (ValueError, OSError):
                _cfg_for_manifest = None
        current = {e["path"]: e for e in source_manifest(root, _cfg_for_manifest)}
        sealed_by_path = {e.get("path"): e for e in sealed if isinstance(e, dict)}
        for path in sorted(set(sealed_by_path) | set(current)):
            if sealed_by_path.get(path) != current.get(path):
                errors.append(f"source tree changed since proof was sealed: {path}")
                if len(errors) > 12:
                    break
    return (not errors), errors, proof


_CMD_HEADER_RE = re.compile(r"^\s*(?:\$|>>>)\s*(.+?)\s*$")
_DUMMY_CMD_RE = re.compile(r"^\s*(?:env\s+\S+=\S+\s+)*(?:echo|printf|cat|true|false|noop|sleep|:|#)\b", re.IGNORECASE)
_EXIT_CODE_RE = re.compile(r"(?:^|[\s,])exit(?:_code)?\s*[:=]\s*(-?\d+)(?=$|[\s,])", re.IGNORECASE)
_FAIL_LINE_RE = re.compile(r"^\s*(?:(?:FIREWALL|BLAST-RADIUS|BENCH|STRUCTURE|CHECK-PROOF)\s+FAIL|RUN\s+\S+:\s+FAIL|FAIL)\b", re.MULTILINE | re.IGNORECASE)
_NEG_FALSE_RE = re.compile(r'"mutation_detected"\s*:\s*false\b', re.IGNORECASE)


def _parse_rerun_blocks(text: str) -> list[tuple[str, str, list[int]]]:
    blocks: list[tuple[str, list[str]]] = []
    cur_header: str | None = None
    cur_lines: list[str] = []
    for line in text.splitlines():
        hm = _CMD_HEADER_RE.match(line)
        if hm:
            if cur_header is not None:
                blocks.append((cur_header, cur_lines))
            cur_header, cur_lines = hm.group(1), []
        elif cur_header is not None:
            cur_lines.append(line)
    if cur_header is not None:
        blocks.append((cur_header, cur_lines))
    return [(hdr, "\n".join(lines), [int(m.group(1)) for m in _EXIT_CODE_RE.finditer("\n".join(lines))]) for hdr, lines in blocks]


def _required_rerun_checks(cfg: dict[str, Any]) -> list[tuple[str, re.Pattern[str]]]:
    checks: list[tuple[str, re.Pattern[str]]] = [
        ("oracle_old", re.compile(r"\bbaseline_old\b|\boracle(?:\.py|\.mjs)?\b[^\n]*--impl\s+['\"]?(?:old|before)\b", re.IGNORECASE)),
        ("oracle_new", re.compile(r"\bbaseline_new\b|\boracle(?:\.py|\.mjs)?\b[^\n]*--impl\s+['\"]?(?:new|after)\b", re.IGNORECASE)),
        ("differential", re.compile(r"\bdifferential(?:\.py|\.mjs)?\b", re.IGNORECASE)),
        ("negative_control", re.compile(r"\bnegative[_-]control(?:\.py|\.mjs)?\b", re.IGNORECASE)),
        ("firewall", re.compile(r"\bfirewall\b", re.IGNORECASE)),
    ]
    if cfg.get("mode") == "partial":
        checks.append(("blast_radius", re.compile(r"\bblast[_-]radius\b", re.IGNORECASE)))
    if cfg.get("tier") == "strict":
        checks.append(("bench", re.compile(r"\bbench(?:\.py|\.mjs)?\b", re.IGNORECASE)))
        checks.append(("structure_or_metrics", re.compile(r"\b(?:metrics(?:\.py|\.mjs)?|structure)\b", re.IGNORECASE)))
    return checks


def _bind_rerun_block(label: str, rx: re.Pattern[str], blocks: list[tuple[str, str, list[int]]], used: set[int]) -> tuple[int | None, str]:
    saw_header = False
    last_reason = "missing command block"
    for idx, (hdr, body, exits) in enumerate(blocks):
        if idx in used or _DUMMY_CMD_RE.match(hdr) or not rx.search(hdr):
            continue
        saw_header = True
        if not exits:
            last_reason = "command block missing exit=0"
        elif any(code != 0 for code in exits):
            last_reason = f"command block recorded non-zero exit ({exits})"
        elif _FAIL_LINE_RE.search(body) or (label == "negative_control" and _NEG_FALSE_RE.search(body)):
            last_reason = "command block body reports failure"
        else:
            return idx, ""
    return None, (last_reason if saw_header else "missing dedicated command block")


def validate_rerun_log(text: str, cfg: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
    """Verify each required check has its own passing (exit=0) command block, not prose keywords."""
    errors: list[str] = []
    found: list[str] = []
    if len(text.strip()) < 40:
        errors.append("rerun log is too short to contain real command transcripts")
    for m in _EXIT_CODE_RE.finditer(text):
        if int(m.group(1)) != 0:
            errors.append(f"rerun log contains failing command exit={m.group(1)}")
    blocks = _parse_rerun_blocks(text)
    if not blocks:
        errors.append("rerun log lacks '$ <command>' blocks with per-check exit=0 lines")
    used: set[int] = set()
    for label, rx in _required_rerun_checks(cfg):
        idx, reason = _bind_rerun_block(label, rx, blocks, used)
        if idx is not None:
            used.add(idx)
            found.append(label)
        else:
            errors.append(f"rerun log missing passing exit=0 block for {label} ({reason})")
    return (not errors), errors, found


def cmd_verify(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    tier = cfg.get("tier", "lite")
    policy = TIER_POLICY.get(tier, TIER_POLICY["lite"])
    if not args.confirm_independent:
        print_teaching_error("missing --confirm-independent", "sign-off must be explicitly attested by an independent fresh-context verifier.", "re-run from a separate verifier session with --confirm-independent.")
        return 1
    expected_v = cfg["owners"]["verifier"]
    if args.by != expected_v:
        print_teaching_error(f"--by {args.by!r} does not match owners.verifier {expected_v!r}", "only the designated verifier identity may sign this bundle.", f"pass --by {expected_v!r} from the independent verifier.")
        return 1
    if args.by in (cfg["owners"].get("builder"), cfg["owners"].get("operator")):
        print_teaching_error("verifier cannot be the builder or operator", "role separation blocks self-certification.", "assign a distinct verifier in .dre/config.json owners.verifier.")
        return 1
    fresh, errs, proof = verify_bundle_freshness(root)
    if not fresh or proof is None:
        print("VERIFY REJECTED: proof bundle is missing or stale:")
        for e in errs:
            print(f"  - {e}")
        print("  fix: re-run 'dre.py proof' (and re-run verification in a fresh clean packet).")
        return 1
    if proof.get("verdict") not in policy["accepted_verdicts"]:
        print_teaching_error(
            f"cannot sign proof with verdict={proof.get('verdict')!r} on tier={tier!r}",
            f"tier={tier!r} only accepts {list(policy['accepted_verdicts'])}. Resolve blockers honestly instead of signing NOT_YET.",
            "run 'dre.py next' to inspect the remaining blockers.",
        )
        return 1
    rerun_meta = None
    if policy["require_rerun_log"] and not args.rerun_log:
        print_teaching_error("signing requires --rerun-log on every tier", "a signed PASS must carry a per-check exit=0 rerun transcript, not just an independence attestation flag.", "rerun the checks in the packed clean copy, capture output, and pass --rerun-log <path>.")
        return 1
    if args.rerun_log:
        src = Path(args.rerun_log).resolve()
        if not src.is_file() or src.stat().st_size == 0:
            print_teaching_error(f"--rerun-log missing or empty: {src}", "cannot verify an empty or missing transcript.", "capture stdout/stderr and exit=0 lines from your clean-copy rerun.")
            return 1
        ok_log, log_errs, checked = validate_rerun_log(src.read_text(encoding="utf-8", errors="replace"), cfg)
        if not ok_log:
            print("VERIFY REJECTED: --rerun-log failed content verification:")
            for e in log_errs:
                print(f"  - {e}")
            print("  fix: rerun every required check inside the packed copy and log each command with exit=0.")
            return 1
        saved = root / DRE_DIR / "verifier-rerun.log"
        shutil.copyfile(src, saved)
        rerun_meta = {"path": saved.relative_to(root).as_posix(), "sha256": sha256_file(saved), "bytes": saved.stat().st_size, "checks_found": checked}
    write_json(root / DRE_DIR / "verifier.json", {"signed": True, "by": args.by, "method": args.method, "confirm_independent": True, "tier": tier, "verdict": proof["verdict"], "bundle_sha256": proof["bundle_sha256"], "rerun_log": rerun_meta, "signed_at": now_iso()})
    print(f"VERIFY SIGNED: by={args.by}  verdict={proof['verdict']}  bundle_sha256={proof['bundle_sha256']}")
    return 0


def _check_verifier_record(root: Path, cfg: dict[str, Any], proof: dict[str, Any] | None, policy: dict[str, Any]) -> list[str]:
    tier = cfg.get("tier", "lite")
    v_path = root / DRE_DIR / "verifier.json"
    if not v_path.is_file():
        return ["missing verifier.json (unsigned)"]
    errors: list[str] = []
    v = read_json(v_path)
    if not v.get("signed") or not v.get("confirm_independent"):
        errors.append("verifier.json is not validly signed")
    if v.get("by") != cfg["owners"]["verifier"] or v.get("by") in (cfg["owners"].get("builder"), cfg["owners"].get("operator")):
        errors.append("verifier identity violates role separation")
    if proof and v.get("bundle_sha256") != proof.get("bundle_sha256"):
        errors.append("verifier signature bundle_sha256 does not match proof.json")
    rl = v.get("rerun_log")
    if policy["require_rerun_log"] and not rl:
        errors.append(f"{tier} tier missing rerun_log record in verifier.json")
    elif rl:
        rp = root / rl["path"]
        if not rp.is_file() or rp.stat().st_size != rl["bytes"] or sha256_file(rp) != rl["sha256"]:
            errors.append("verifier rerun_log missing or modified")
        else:
            ok_log, log_errs, _ = validate_rerun_log(rp.read_text(encoding="utf-8", errors="replace"), cfg)
            if not ok_log:
                errors.extend([f"verifier rerun_log content invalid: {e}" for e in log_errs])
    return errors


def _check_proof_metadata(root: Path, proof: dict[str, Any] | None, tier: str, policy: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if proof:
        if proof.get("verdict") not in policy["accepted_verdicts"]:
            errors.append(f"proof verdict is {proof.get('verdict')!r}, expected one of {list(policy['accepted_verdicts'])} for tier={tier!r}")
        nc = (proof.get("behavior") or {}).get("negative_control")
        valid_nc = (
            isinstance(nc, dict)
            and nc.get("mutation_detected") is True
            and type(nc.get("baseline_exit_code")) is int
            and nc.get("baseline_exit_code") == 0
            and type(nc.get("mutated_exit_code")) is int
            and nc.get("mutated_exit_code") != 0
        )
        if not valid_nc:
            errors.append("proof lacks executed negative_control record proving oracle failed on mutation")
        else:
            reject_reason = _negative_control_rejection_reason(nc)
            if reject_reason:
                errors.append(reject_reason)
            if nc.get("log") not in {e.get("path") for e in (proof.get("evidence") or [])}:
                errors.append("negative_control log is not sealed in proof evidence[]")
    arch_path = root / DRE_DIR / "archive.json"
    if not arch_path.is_file():
        errors.append("missing archive.json")
    else:
        arch = read_json(arch_path)
        ap = root / arch.get("archive_path", "")
        if not ap.is_file() or sha256_file(ap) != arch.get("sha256"):
            errors.append("archive tar missing or SHA256 mismatch")
    return errors


def cmd_check_proof(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    tier = cfg.get("tier", "lite")
    policy = TIER_POLICY.get(tier, TIER_POLICY["lite"])
    _fresh, errors, proof = verify_bundle_freshness(root)
    errors.extend(_check_proof_metadata(root, proof, tier, policy))
    errors.extend(_check_verifier_record(root, cfg, proof, policy))
    if errors:
        print("CHECK-PROOF FAIL:")
        for e in errors:
            print(f"  - {e}")
        print("  fix: resolve the integrity/freshness error above and re-run 'dre.py proof' + independent verification.")
        return 1
    assert proof is not None
    print(f"CHECK-PROOF PASS: tier={tier} verdict={proof['verdict']} fresh, signed, role-separated (bundle_sha256={proof['bundle_sha256']})")
    return 0

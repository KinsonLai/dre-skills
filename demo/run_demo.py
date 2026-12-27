#!/usr/bin/env python3
"""Run the complete DRE demo end-to-end inside a clean temporary directory."""
from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEMO_ROOT = Path(__file__).resolve().parent
REPO_ROOT = DEMO_ROOT.parent
DRE_CLI = REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py"


def run(cmd: list[str], cwd: Path, expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    cp = subprocess.run(
        cmd,
        cwd=str(cwd),
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=180,
    )
    if expect_ok and cp.returncode != 0:
        raise RuntimeError(f"command failed ({cp.returncode}): {cmd}\nstdout:\n{cp.stdout}\nstderr:\n{cp.stderr}")
    if not expect_ok and cp.returncode == 0:
        raise RuntimeError(f"expected failure but succeeded: {cmd}\nstdout:\n{cp.stdout}")
    return cp


def compute_drill_cost(work: Path, pkg: str) -> tuple[dict[str, int], str]:
    base = work / pkg
    spike = work / "drills" / "student15" / pkg
    files_touched = 0
    loc_changed = 0
    diff_chunks = []
    for p in sorted(base.rglob("*.py")):
        rel = p.relative_to(base)
        other = spike / rel
        a = p.read_text(encoding="utf-8").splitlines()
        b = other.read_text(encoding="utf-8").splitlines()
        diff = list(difflib.unified_diff(a, b, fromfile=f"a/{pkg}/{rel}", tofile=f"b/{pkg}/{rel}", lineterm=""))
        if diff:
            files_touched += 1
            loc_changed += sum(1 for ln in diff if (ln.startswith("+") or ln.startswith("-")) and not ln.startswith(("+++", "---")))
            diff_chunks.append("\n".join(diff))
    cost = {
        "files_touched": files_touched,
        "modules_touched": files_touched,
        "core_files_touched": files_touched,
        "public_changes": 0,
        "loc_changed": loc_changed,
    }
    return cost, "\n\n".join(diff_chunks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", help="Optional directory to build the demo workspace in (keeps files)")
    ap.add_argument("--export-artifacts", action="store_true", help="Write reproducible JSON summary into demo/artifacts/")
    ap.add_argument("--fast", action="store_true", help="Use fewer benchmark iterations for fast test runs")
    args = ap.parse_args()
    fast_mode = args.fast or (os.environ.get("DRE_FAST_BENCH") == "1" and os.environ.get("DRE_FULL_TESTS") != "1")

    tmp_ctx = None
    if args.workdir:
        work = Path(args.workdir).resolve()
        if work.exists():
            shutil.rmtree(work)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="dre-demo-")
        work = Path(tmp_ctx.name) / "demo"

    try:
        shutil.copytree(DEMO_ROOT, work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".dre"))

        # 1. Read-only patch + hotspot scan (works before init)
        scan = run([sys.executable, str(DRE_CLI), "scan", str(work / "legacy")], work)

        # 2. Initialize strict full-core workspace with distinct roles
        run([
            sys.executable, str(DRE_CLI), "init",
            "--name", "demo-pricing", "--tier", "strict", "--mode", "full-core",
            "--old-core", "legacy", "--new-core", "core",
            "--forbidden", "from legacy", "--forbidden", "import legacy",
            "--forbidden-module", "legacy",
            "--operator", "demo-operator", "--builder", "demo-builder", "--verifier", "demo-verifier",
        ], work)

        dre_dir = work / ".dre"
        cfg_path = dre_dir / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        # Deliberately set free-text note only — proof must still reject until negative_control actually executes.
        cfg["oracle"]["negative_control"] = "note: VIP shipping mutated via temp copy of core/pricing.py"
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

        # 3. Record closed ledger (harvested patch rules)
        ledger_entries = [
            ("K-001", "VIP orders receive 8% discount applied before bulk discount.", "business", "high", "covered", "preserve"),
            ("K-002", "Bulk 5% discount applies when total quantity across all lines >= 10.", "business", "high", "covered", "preserve"),
            ("K-003", "SAVE10 coupon gives 10% off for regular orders and is silently ignored for VIP.", "business", "high", "covered", "preserve"),
            ("K-004", "FLAT500 subtracts 500 cents only when subtotal >= 5000 cents.", "business", "high", "covered", "preserve"),
            ("K-005", "Tax is 8% rounded half-up: (taxable * 8 + 50) // 100.", "business", "high", "covered", "preserve"),
            ("K-006", "Shipping is 0 for empty carts, VIP, or taxable >= 5000; else 799.", "business", "high", "covered", "preserve"),
            ("K-007", "Omitted or None customer defaults to regular; bool rejected for qty/price.", "contract", "medium", "covered", "preserve"),
            ("K-008", "Repeated JSON deep-cloning, inside-loop regex compile, and duplicate-SKU scan were hotfix leftovers, not contract.", "accidental", "low", "retired", "drop"),
        ]
        with (dre_dir / "ledger.jsonl").open("w", encoding="utf-8") as fh:
            for kid, stmt, kind, risk, status, disp in ledger_entries:
                entry = {
                    "id": kid,
                    "statement": stmt,
                    "kind": kind,
                    "risk": risk,
                    "evidence": "E3" if status == "covered" else "E2",
                    "sources": ["code:legacy/pricing.py", "code:legacy/discounts.py", "test:oracle.py"],
                    "disposition": disp,
                    "status": status,
                    "oracle": ["baseline_old", "differential"],
                    "new_core": ["core/pricing.py"] if status == "covered" else [],
                    "owner": "demo-operator",
                }
                if disp == "drop":
                    entry["approved_by"] = "demo-operator"
                    entry["reason"] = "Implementation artifact; observable totals preserved by K-001..K-007."
                fh.write(json.dumps(entry) + "\n")

        # 4. Configure argv-only commands (shell=False), benchmark, structure, and conformance
        (dre_dir / "commands.json").write_text(json.dumps({
            "baseline_old": {"cmd": [sys.executable, "oracle.py", "--impl", "old"]},
            "baseline_new": {"cmd": [sys.executable, "oracle.py", "--impl", "new"]},
            "differential": {"cmd": [sys.executable, "differential.py"]},
            "negative_control": {"cmd": [sys.executable, "negative_control.py"]},
        }, indent=2) + "\n", encoding="utf-8")

        b_samples, b_warmups, b_resamples = (3, 0, 200) if fast_mode else (9, 1, 1000)
        (dre_dir / "benchmark.json").write_text(json.dumps({
            "command": [sys.executable, "bench.py", "--impl", "{variant}"],
            "variants": {"old": "old", "new": "new"},
            "samples": b_samples, "warmups": b_warmups, "timeout": 60, "seed": 20260103, "resamples": b_resamples,
            "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1,
            "metrics": {
                "p50_ms": {"direction": "lower", "primary": True},
                "p95_ms": {"direction": "lower", "primary": True},
            },
        }, indent=2) + "\n", encoding="utf-8")

        (dre_dir / "structure.json").write_text(json.dumps({
            "command": [sys.executable, "metrics.py", "--impl", "{variant}"],
            "variants": {"old": "old", "new": "new"},
            "timeout": 60, "min_improvement": 0.05, "max_regression": 0.05, "min_improved_primary": 2,
            "metrics": {
                "core_loc": {"direction": "lower", "primary": True},
                "core_complexity": {"direction": "lower", "primary": True},
            },
        }, indent=2) + "\n", encoding="utf-8")

        # 5. Archive old core, audit commands, run baseline_old
        run([sys.executable, str(DRE_CLI), "archive"], work)
        audit = run([sys.executable, str(DRE_CLI), "audit-commands", "--strict"], work)
        run([sys.executable, str(DRE_CLI), "run", "baseline_old"], work)

        # 6. Verify AST + pattern firewall catches BOTH direct import and importlib alias bypass
        bad_file = work / "core" / "_bad_tmp.py"
        bad_file.write_text("from legacy.pricing import calculate\n", encoding="utf-8")
        run([sys.executable, str(DRE_CLI), "firewall"], work, expect_ok=False)
        bad_file.write_text(
            "import importlib as il\nmod = il.import_module('leg' + 'acy.pricing')\n",
            encoding="utf-8",
        )
        run([sys.executable, str(DRE_CLI), "firewall"], work, expect_ok=False)
        bad_file.unlink()
        run([sys.executable, str(DRE_CLI), "firewall"], work)

        # 7. Run new baseline + differential parity
        run([sys.executable, str(DRE_CLI), "run", "baseline_new"], work)
        diff_cp = run([sys.executable, str(DRE_CLI), "run", "differential"], work)
        (dre_dir / "conformance.json").write_text(json.dumps({
            "discrepancies_triaged": True,
            "unexplained_discrepancies": 0,
        }, indent=2) + "\n", encoding="utf-8")

        # 8. Compute extension drill dynamically from real spike diff
        old_cost, old_diff = compute_drill_cost(work, "legacy")
        new_cost, new_diff = compute_drill_cost(work, "core")
        drill_check = run([sys.executable, str(work / "drills" / "student15" / "check.py")], work)
        ev_file = dre_dir / "evidence" / "extension-student15.md"
        ev_file.write_text(
            "# Extension Drill X-001: STUDENT15\n\n"
            f"Smoke check: `{drill_check.stdout.strip()}`\n\n"
            f"## Legacy diff\n```diff\n{old_diff}\n```\n\n"
            f"## New core diff\n```diff\n{new_diff}\n```\n",
            encoding="utf-8",
        )
        (dre_dir / "extension.json").write_text(json.dumps({
            "min_drills": 1,
            "drills": [{
                "id": "X-001",
                "feature": "Add STUDENT15 coupon (15% off, regular only)",
                "timebox_minutes": 15,
                "old": old_cost,
                "new": new_cost,
                "evidence": ".dre/evidence/extension-student15.md",
                "verified_by": "demo-verifier",
            }],
        }, indent=2) + "\n", encoding="utf-8")

        # 9a. Free-text negative control note alone must be REJECTED by proof!
        run([sys.executable, str(DRE_CLI), "proof", "--no-rerun"], work, expect_ok=False)

        # 9b. Execute real negative_control (mutates temp copy + invokes oracle.py subprocess -> exit 1)
        neg = run([sys.executable, str(DRE_CLI), "run", "negative_control"], work)

        # 9c. Seal proof bundle (reruns benchmark, structure, extension, hashes everything)
        run([sys.executable, str(DRE_CLI), "proof"], work)
        proof = json.loads((dre_dir / "proof.json").read_text(encoding="utf-8"))

        # 10. Reject builder & operator self-signing
        run([
            sys.executable, str(DRE_CLI), "verify",
            "--by", "demo-builder", "--method", "self-check", "--confirm-independent",
        ], work, expect_ok=False)
        run([
            sys.executable, str(DRE_CLI), "verify",
            "--by", "demo-operator", "--method", "operator-check", "--confirm-independent",
        ], work, expect_ok=False)

        # 11. Pack clean-room verifier copy (no .git), rerun checks inside it, sign original with rerun log
        packet = work.parent / "verifier-packet"
        run([sys.executable, str(DRE_CLI), "pack-verifier", "--out", str(packet), "--force"], work)
        rerun_lines = []
        for cmd in (
            [sys.executable, "oracle.py", "--impl", "old"],
            [sys.executable, "oracle.py", "--impl", "new"],
            [sys.executable, "differential.py"],
            [sys.executable, "negative_control.py"],
            [sys.executable, str(DRE_CLI), "firewall", "--root", "."],
            [sys.executable, str(DRE_CLI), "audit-commands", "--root", ".", "--strict"],
            [sys.executable, "bench.py", "--impl", "new"],
            [sys.executable, "metrics.py", "--impl", "new"],
        ):
            r = run(cmd, packet)
            rerun_lines.append(f"$ {' '.join(cmd)}\nexit={r.returncode}\n{r.stdout.strip()}\n")
        rerun_log = work.parent / "verifier-rerun.log"
        rerun_log.write_text("\n".join(rerun_lines), encoding="utf-8")

        run([
            sys.executable, str(DRE_CLI), "verify",
            "--by", "demo-verifier",
            "--method", "clean-copy rerun: oracle (old/new), differential, negative_control, firewall, audit-commands, bench, metrics",
            "--rerun-log", str(rerun_log),
            "--confirm-independent",
        ], work)
        run([sys.executable, str(DRE_CLI), "check-proof"], work)

        # 12. Prove tampering breaks check-proof
        tamper = work.parent / "tamper-check"
        shutil.copytree(work, tamper)
        sealed = json.loads((tamper / ".dre" / "results.json").read_text(encoding="utf-8"))
        first_log = tamper / sealed["differential"]["log"]
        first_log.write_text(first_log.read_text(encoding="utf-8") + " ", encoding="utf-8")
        run([sys.executable, str(DRE_CLI), "check-proof"], tamper, expect_ok=False)

        # Print crisp summary
        p50 = proof["speed"]["metrics"]["p50_ms"]
        p95 = proof["speed"]["metrics"]["p95_ms"]
        loc = proof["cleanliness"]["metrics"]["core_loc"]
        cpx = proof["cleanliness"]["metrics"]["core_complexity"]
        ext = proof["extensibility"]["drills"][0]
        nc = proof["behavior"]["negative_control"]
        scan_summary_line = scan.stdout.splitlines()[1].strip()
        diff_summary_line = diff_cp.stdout.strip()
        if args.export_artifacts:
            art_dir = DEMO_ROOT / "artifacts"
            art_dir.mkdir(parents=True, exist_ok=True)
            bench_res = json.loads((dre_dir / "benchmark-result.json").read_text(encoding="utf-8"))
            summary = {
                "scan_summary": scan_summary_line,
                "differential_summary": diff_summary_line,
                "differential_cases": 605,
                "environment": bench_res.get("environment", {}),
                "samples": bench_res.get("samples"),
                "verdict": proof["verdict"],
                "bundle_sha256": proof["bundle_sha256"],
                "negative_control": nc,
                "speed": {
                    "p50_ms": {k: p50[k] for k in ("median_old", "median_new", "ratio_better_below_1", "ci95_low", "ci95_high", "classification")},
                    "p95_ms": {k: p95[k] for k in ("median_old", "median_new", "ratio_better_below_1", "ci95_low", "ci95_high", "classification")},
                },
                "structure": {
                    "core_loc": {k: loc[k] for k in ("old", "new", "ratio_better_below_1", "classification")},
                    "core_complexity": {k: cpx[k] for k in ("old", "new", "ratio_better_below_1", "classification")},
                },
                "extension": {
                    "id": ext["id"],
                    "feature": ext["feature"],
                    "old_files": old_cost["files_touched"],
                    "old_lines": old_cost["loc_changed"],
                    "burden_old": ext["burden_old"],
                    "new_files": new_cost["files_touched"],
                    "new_lines": new_cost["loc_changed"],
                    "burden_new": ext["burden_new"],
                },
            }
            (art_dir / "demo-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print("=== DRE Pricing Core Demo Summary ===")
        print(f"Scan:            {scan_summary_line}")
        print(f"Command audit:   {audit.stdout.strip()}")
        print(f"Neg-ctrl gate:   free-text note rejected; real oracle run clean={nc['baseline_exit_code']} mutated={nc['mutated_exit_code']} ({', '.join(nc['failing_cases'])})")
        print(f"Differential:    {diff_summary_line}")
        print("Firewall:        direct import & importlib alias bypass caught (exit 1); clean core passed (exit 0)")
        print(f"Speed p50_ms:    {p50['median_old']:.4f} -> {p50['median_new']:.4f}  (R={p50['ratio_better_below_1']:.3f}, CI95=[{p50['ci95_low']:.3f}, {p50['ci95_high']:.3f}], {p50['classification']})")
        print(f"Speed p95_ms:    {p95['median_old']:.4f} -> {p95['median_new']:.4f}  (R={p95['ratio_better_below_1']:.3f}, CI95=[{p95['ci95_low']:.3f}, {p95['ci95_high']:.3f}], {p95['classification']})")
        print(f"core_loc:        {int(loc['old'])} -> {int(loc['new'])}  ({(loc['new'] - loc['old']) / loc['old'] * 100:.1f}%)")
        print(f"core_complexity: {int(cpx['old'])} -> {int(cpx['new'])}  ({(cpx['new'] - cpx['old']) / cpx['old'] * 100:.1f}%)")
        old_f_lbl = "file" if old_cost["files_touched"] == 1 else "files"
        new_f_lbl = "file" if new_cost["files_touched"] == 1 else "files"
        old_l_lbl = "line" if old_cost["loc_changed"] == 1 else "lines"
        new_l_lbl = "line" if new_cost["loc_changed"] == 1 else "lines"
        print(f"Extension X-001: old {old_cost['files_touched']} {old_f_lbl} / {old_cost['loc_changed']} {old_l_lbl} (burden {ext['burden_old']}) -> new {new_cost['files_touched']} {new_f_lbl} / {new_cost['loc_changed']} {new_l_lbl} (burden {ext['burden_new']})")
        print(f"Proof verdict:   {proof['verdict']}  bundle_sha256={proof['bundle_sha256'][:16]}...")
        print("Self-sign block: builder rejected, operator rejected")
        print("Clean verify:    SIGNED by demo-verifier, check-proof PASS")
        print("Tamper test:     1-byte edit to differential log -> check-proof FAIL (caught)")
        return 0
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())

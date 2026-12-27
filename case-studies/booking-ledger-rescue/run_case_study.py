#!/usr/bin/env python3
"""End-to-end reproducible runner for the booking-ledger rescue case study.

Runs inside a temporary directory via dre.py and intentionally asserts HONEST
outcomes: 6 latent bugs reproduced & fixed, 0 unexplained differential diffs,
higher/flatter LOC or non-faster latency reported faithfully, and strict
proof honestly returning NOT_YET (refusing verifier sign-off).
"""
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

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
DRE_CLI = REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py"
ARTIFACTS_DIR = CS_ROOT / "artifacts"


def run(cmd: list[str], cwd: Path, expect_ok: bool | None = True) -> subprocess.CompletedProcess[str]:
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
    if expect_ok is True and cp.returncode != 0:
        raise RuntimeError(f"command failed ({cp.returncode}): {cmd}\nstdout:\n{cp.stdout}\nstderr:\n{cp.stderr}")
    if expect_ok is False and cp.returncode == 0:
        raise RuntimeError(f"expected failure but succeeded: {cmd}\nstdout:\n{cp.stdout}")
    return cp


def _patch_late_cancel_fee_legacy(work: Path) -> tuple[dict[str, int], str]:
    """Apply late-cancel fee spike (cancel within 2 days charges 500c) in a temp copy of legacy."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "legacy"
        shutil.copytree(work / "legacy", tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

        # Touch 1: pricing.py (fee constant + helper)
        p_py = tmp / "pricing.py"
        p_src = p_py.read_text(encoding="utf-8")
        p_py.write_text(p_src + "\nLATE_CANCEL_FEE_CENTS = 500\n\ndef late_cancel_fee(day, cancel_day):\n    return LATE_CANCEL_FEE_CENTS if (day - cancel_day) <= 2 else 0\n", encoding="utf-8")

        # Touch 2: bookings.py (import + deduct fee on refund)
        b_py = tmp / "bookings.py"
        b_src = b_py.read_text(encoding="utf-8")
        b_src = b_src.replace(
            "from .pricing import compute_charge",
            "from .pricing import compute_charge, late_cancel_fee",
        )
        b_src = b_src.replace(
            '        store["credits"][booking["user_id"]] = store["credits"].get(booking["user_id"], 0) + booking["charged_cents"]',
            '        penalty = late_cancel_fee(booking["day"], cancel_day)\n'
            '        refund = max(0, booking["charged_cents"] - penalty)\n'
            '        store["credits"][booking["user_id"]] = store["credits"].get(booking["user_id"], 0) + refund',
        )
        b_py.write_text(b_src, encoding="utf-8")

        return _diff_trees(work / "legacy", tmp, "legacy")


def _patch_late_cancel_fee_core(work: Path) -> tuple[dict[str, int], str]:
    """Apply the identical late-cancel fee spike in a temp copy of core (single policy edit)."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "core"
        shutil.copytree(work / "core", tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

        s_py = tmp / "service.py"
        s_src = s_py.read_text(encoding="utf-8")
        s_src = s_src.replace(
            "    return store.cancel_and_refund(booking_id, booking.charged_cents).to_dict()",
            "    penalty = 500 if (booking.day - cancel_day) <= 2 else 0\n"
            "    return store.cancel_and_refund(booking_id, max(0, booking.charged_cents - penalty)).to_dict()",
        )
        s_py.write_text(s_src, encoding="utf-8")
        return _diff_trees(work / "core", tmp, "core")


def _diff_trees(orig: Path, spiked: Path, label: str) -> tuple[dict[str, int], str]:
    files_touched = 0
    loc_changed = 0
    chunks = []
    for p in sorted(orig.rglob("*.py")):
        rel = p.relative_to(orig)
        other = spiked / rel
        a = p.read_text(encoding="utf-8").splitlines()
        b = other.read_text(encoding="utf-8").splitlines()
        diff = list(difflib.unified_diff(a, b, fromfile=f"a/{label}/{rel}", tofile=f"b/{label}/{rel}", lineterm=""))
        if diff:
            files_touched += 1
            loc_changed += sum(1 for ln in diff if (ln.startswith("+") or ln.startswith("-")) and not ln.startswith(("+++", "---")))
            chunks.append("\n".join(diff))
    cost = {
        "files_touched": files_touched,
        "modules_touched": files_touched,
        "core_files_touched": files_touched,
        "public_changes": 0,
        "loc_changed": loc_changed,
    }
    return cost, "\n\n".join(chunks)


def build_ledger() -> list[dict]:
    return [
        {"id": "K-001", "statement": "Creating a booking debits price - discount + fee from user credits and marks slot booked.", "kind": "contract", "risk": "high", "evidence": "E3", "sources": ["code:legacy/bookings.py:6", "test:oracle.py::basic_create"], "disposition": "preserve", "status": "covered", "oracle": ["baseline_old", "differential"], "new_core": ["core/service.py:create_booking"], "owner": "cs-operator"},
        {"id": "K-002", "statement": "Coupons enforce global redemption limit across active bookings.", "kind": "business", "risk": "high", "evidence": "E3", "sources": ["code:legacy/pricing.py:21", "test:oracle.py::coupon_limit"], "disposition": "preserve", "status": "covered", "oracle": ["baseline_old", "differential"], "new_core": ["core/policies.py:compute_quote"], "owner": "cs-operator"},
        {"id": "K-003", "statement": "Pending cancellations refund credits and release both slot and coupon redemption.", "kind": "business", "risk": "high", "evidence": "E3", "sources": ["code:legacy/bookings.py:69", "test:oracle.py::pending_cancel_refund"], "disposition": "preserve", "status": "covered", "oracle": ["baseline_old", "differential"], "new_core": ["core/store.py:cancel_and_refund"], "owner": "cs-operator"},
        {"id": "K-004", "statement": "Idempotency retry by same user returns original booking instead of 'slot unavailable' (fixes B1).", "kind": "reliability", "risk": "high", "evidence": "E3", "sources": ["code:legacy/bookings.py:12", "test:findings_repro.py::B1"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B1: retry masked by availability check.", "oracle": ["findings_repro"], "new_core": ["core/service.py:create_booking"], "owner": "cs-operator"},
        {"id": "K-005", "statement": "Cancelling a paid_declared booking refunds credits and releases coupon redemption (fixes B2).", "kind": "business", "risk": "critical", "evidence": "E3", "sources": ["code:legacy/bookings.py:70", "test:findings_repro.py::B2"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B2: silent credit loss on paid_declared cancel.", "oracle": ["findings_repro"], "new_core": ["core/store.py:cancel_and_refund"], "owner": "cs-operator"},
        {"id": "K-006", "statement": "Overlapping waivers apply max single waiver and do not silently drop coupons (fixes B3/B3b).", "kind": "business", "risk": "high", "evidence": "E3", "sources": ["code:legacy/pricing.py:8", "test:findings_repro.py::B3"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B3: double-subtraction & silent coupon ignore.", "oracle": ["findings_repro"], "new_core": ["core/policies.py:compute_quote"], "owner": "cs-operator"},
        {"id": "K-007", "statement": "Status transitions enforce ALLOWED_TRANSITIONS so cancelled bookings cannot revert (fixes B4).", "kind": "reliability", "risk": "high", "evidence": "E3", "sources": ["code:legacy/bookings.py:55", "test:findings_repro.py::B4"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B4: late status transition overwrote cancel.", "oracle": ["findings_repro"], "new_core": ["core/store.py:compare_and_set_status"], "owner": "cs-operator"},
        {"id": "K-008", "statement": "Write path enforces the same 30-day booking window as read queries (fixes B5).", "kind": "contract", "risk": "high", "evidence": "E3", "sources": ["code:legacy/validation.py:7", "test:findings_repro.py::B5"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B5: missing write-side window guard.", "oracle": ["findings_repro"], "new_core": ["core/service.py:create_booking"], "owner": "cs-operator"},
        {"id": "K-009", "statement": "list_bookings counts and sorts all bookings before slicing pages, removing the 50-row cap (fixes B6).", "kind": "data", "risk": "medium", "evidence": "E3", "sources": ["code:legacy/queries.py:16", "test:findings_repro.py::B6"], "disposition": "intentional-change", "status": "approved-change", "approved_by": "cs-operator", "reason": "B6: pagination over capped fetch broke total/pages.", "oracle": ["findings_repro"], "new_core": ["core/service.py:list_bookings"], "owner": "cs-operator"},
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", help="Optional directory to keep the temporary DRE workspace")
    ap.add_argument("--export-artifacts", action="store_true", help="Write reproducible JSON/JSONL reports into artifacts/")
    ap.add_argument("--fast", action="store_true", help="Use fewer benchmark iterations for fast test runs")
    args = ap.parse_args()
    fast_mode = args.fast or (os.environ.get("DRE_FAST_BENCH") == "1" and os.environ.get("DRE_FULL_TESTS") != "1")

    tmp_ctx = None
    if args.workdir:
        work = Path(args.workdir).resolve()
        if work.exists():
            shutil.rmtree(work)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="dre-cs-booking-")
        work = Path(tmp_ctx.name) / "cs"

    try:
        shutil.copytree(CS_ROOT, work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".dre", "artifacts"))

        # 1. Scan messy multi-file legacy package
        scan = run([sys.executable, str(DRE_CLI), "scan", str(work / "legacy"), "--json"], work)
        scan_data = json.loads(scan.stdout)

        # 2. Init strict workspace with role separation
        run([
            sys.executable, str(DRE_CLI), "init",
            "--name", "booking-ledger-rescue", "--tier", "strict", "--mode", "full-core",
            "--old-core", "legacy", "--new-core", "core",
            "--forbidden", "from legacy", "--forbidden", "import legacy",
            "--forbidden-module", "legacy",
            "--operator", "cs-operator", "--builder", "cs-builder", "--verifier", "cs-verifier",
        ], work)

        dre_dir = work / ".dre"
        ledger = build_ledger()
        (dre_dir / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ledger), encoding="utf-8")

        (dre_dir / "commands.json").write_text(json.dumps({
            "baseline_old": {"cmd": [sys.executable, "oracle.py", "--impl", "old"]},
            "baseline_new": {"cmd": [sys.executable, "oracle.py", "--impl", "new"]},
            "differential": {"cmd": [sys.executable, "differential.py"]},
            "findings_repro": {"cmd": [sys.executable, "findings_repro.py"]},
            "negative_control": {"cmd": [sys.executable, "negative_control.py"]},
        }, indent=2) + "\n", encoding="utf-8")

        b_samples, b_warmups, b_resamples = (3, 0, 200) if fast_mode else (9, 1, 1000)
        (dre_dir / "benchmark.json").write_text(json.dumps({
            "command": [sys.executable, "bench.py", "--impl", "{variant}"],
            "variants": {"old": "old", "new": "new"},
            "samples": b_samples, "warmups": b_warmups, "timeout": 60, "seed": 20260402, "resamples": b_resamples,
            "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1,
            "metrics": {"p50_ms": {"direction": "lower", "primary": True}},
        }, indent=2) + "\n", encoding="utf-8")

        # Note: deliberately pre-register all 3 structure metrics (LOC, complexity, max function lines)
        # so any LOC increase is reported honestly rather than hidden.
        (dre_dir / "structure.json").write_text(json.dumps({
            "command": [sys.executable, "metrics.py", "--impl", "{variant}"],
            "variants": {"old": "old", "new": "new"},
            "timeout": 60, "min_improvement": 0.05, "max_regression": 0.05, "min_improved_primary": 2,
            "metrics": {
                "core_loc": {"direction": "lower", "primary": True},
                "core_complexity": {"direction": "lower", "primary": False},
                "max_function_lines": {"direction": "lower", "primary": True},
            },
        }, indent=2) + "\n", encoding="utf-8")

        # 3. Archive, audit commands, firewall, oracle, negative control, differential, findings
        run([sys.executable, str(DRE_CLI), "archive"], work)
        run([sys.executable, str(DRE_CLI), "audit-commands", "--strict"], work)
        run([sys.executable, str(DRE_CLI), "firewall"], work)
        oracle_old = run([sys.executable, str(DRE_CLI), "run", "baseline_old"], work)
        oracle_new = run([sys.executable, str(DRE_CLI), "run", "baseline_new"], work)
        neg = run([sys.executable, str(DRE_CLI), "run", "negative_control"], work)
        diff_cp = run([sys.executable, str(DRE_CLI), "run", "differential"], work)
        findings_cp = run([sys.executable, str(DRE_CLI), "run", "findings_repro"], work)

        diff_report = json.loads((work / json.loads((dre_dir / "results.json").read_text())["differential"]["log"]).read_text(encoding="utf-8").split("--- stdout ---\n", 1)[1].split("\n--- stderr ---", 1)[0].strip())
        findings_report = json.loads((work / json.loads((dre_dir / "results.json").read_text())["findings_repro"]["log"]).read_text(encoding="utf-8").split("--- stdout ---\n", 1)[1].split("\n--- stderr ---", 1)[0].strip())
        assert not diff_report["unexplained_diffs"], diff_report

        (dre_dir / "conformance.json").write_text(json.dumps({
            "discrepancies_triaged": True,
            "unexplained_discrepancies": 0,
        }, indent=2) + "\n", encoding="utf-8")

        # 4. Extension drill computed live from real diffs
        old_cost, old_diff = _patch_late_cancel_fee_legacy(work)
        new_cost, new_diff = _patch_late_cancel_fee_core(work)
        ev_file = dre_dir / "evidence" / "extension-late-cancel-fee.md"
        ev_file.write_text(
            "# Extension Drill X-001: Late Cancel Fee\n\n"
            f"## Legacy diff\n```diff\n{old_diff}\n```\n\n"
            f"## Core diff\n```diff\n{new_diff}\n```\n",
            encoding="utf-8",
        )
        (dre_dir / "extension.json").write_text(json.dumps({
            "min_drills": 1,
            "drills": [{
                "id": "X-001",
                "feature": "Charge 500c fee when cancelling within 2 days of slot",
                "timebox_minutes": 20,
                "old": old_cost,
                "new": new_cost,
                "evidence": ".dre/evidence/extension-late-cancel-fee.md",
                "verified_by": "cs-verifier",
            }],
        }, indent=2) + "\n", encoding="utf-8")

        # 5. Run strict proof — expected to honestly return NOT_YET (exit 1) because LOC/latency are NOT strictly better!
        proof_cp = run([sys.executable, str(DRE_CLI), "proof"], work, expect_ok=None)
        proof = json.loads((dre_dir / "proof.json").read_text(encoding="utf-8"))
        assert proof["verdict"] == "not_yet", f"Expected honest not_yet verdict, got {proof['verdict']}"
        assert proof_cp.returncode == 1

        # 6. Verify dre.py verify REFUSES to sign a not_yet proof!
        run([
            sys.executable, str(DRE_CLI), "verify",
            "--by", "cs-verifier", "--method", "clean-copy rerun", "--confirm-independent",
        ], work, expect_ok=False)

        if args.export_artifacts:
            ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
            (ARTIFACTS_DIR / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ledger), encoding="utf-8")
            (ARTIFACTS_DIR / "differential-report.json").write_text(json.dumps(diff_report, indent=2) + "\n", encoding="utf-8")
            (ARTIFACTS_DIR / "findings-report.json").write_text(json.dumps(findings_report, indent=2) + "\n", encoding="utf-8")
            (ARTIFACTS_DIR / "structure-report.json").write_text(json.dumps(proof["cleanliness"], indent=2) + "\n", encoding="utf-8")
            (ARTIFACTS_DIR / "bench-report.json").write_text(json.dumps(proof["speed"], indent=2) + "\n", encoding="utf-8")
            (ARTIFACTS_DIR / "extension-report.json").write_text(json.dumps(proof["extensibility"], indent=2) + "\n", encoding="utf-8")
            (ARTIFACTS_DIR / "proof-summary.json").write_text(json.dumps({
                "verdict": proof["verdict"],
                "blockers": proof["blockers"],
                "behavior": proof["behavior"],
                "knowledge": proof["knowledge"],
                "scan_summary": {
                    "files_scanned": scan_data["files_scanned"],
                    "non_empty_lines": scan_data["non_empty_lines"],
                    "marker_count": scan_data["marker_count"],
                },
            }, indent=2) + "\n", encoding="utf-8")

        p50 = proof["speed"]["metrics"]["p50_ms"]
        loc = proof["cleanliness"]["metrics"]["core_loc"]
        cpx = proof["cleanliness"]["metrics"]["core_complexity"]
        mfn = proof["cleanliness"]["metrics"]["max_function_lines"]
        ext = proof["extensibility"]["drills"][0]
        print("=== DRE Booking-Ledger Case Study (Honest Mixed Result) ===")
        print(f"Scan (legacy):   files={scan_data['files_scanned']} lines={scan_data['non_empty_lines']} markers={scan_data['marker_count']}")
        print(f"Oracle & neg:    old=PASS new=PASS neg_ctrl=clean:{proof['behavior']['negative_control']['baseline_exit_code']}/mutated:{proof['behavior']['negative_control']['mutated_exit_code']}")
        print(f"Differential:    {diff_report['total_cases']} cases | matched_preserve={diff_report['matched_preserve']} | approved_fixes={diff_report['approved_change_total']} | unexplained={len(diff_report['unexplained_diffs'])}")
        print(f"Latent bugs:     {findings_report['findings_reproduced']} reproduced in legacy & fixed in core (B1-B6)")
        print(f"core_loc:        {int(loc['old'])} -> {int(loc['new'])} ({(loc['new'] - loc['old']) / loc['old'] * 100:+.1f}%, {loc['classification']})")
        print(f"core_complexity: {int(cpx['old'])} -> {int(cpx['new'])} ({(cpx['new'] - cpx['old']) / cpx['old'] * 100:+.1f}%, {cpx['classification']})")
        print(f"max_func_lines:  {int(mfn['old'])} -> {int(mfn['new'])} ({(mfn['new'] - mfn['old']) / mfn['old'] * 100:+.1f}%, {mfn['classification']})")
        print(f"Speed p50_ms:    {p50['median_old']:.4f} -> {p50['median_new']:.4f} (R={p50['ratio_better_below_1']:.3f}, CI95=[{p50['ci95_low']:.3f}, {p50['ci95_high']:.3f}], {p50['classification']})")
        print(f"Extension X-001: old {old_cost['files_touched']} files/{old_cost['loc_changed']} lines (burden {ext['burden_old']}) -> new {new_cost['files_touched']} file/{new_cost['loc_changed']} lines (burden {ext['burden_new']})")
        print(f"Strict verdict:  {proof['verdict'].upper()} (exit 1, verify refused to sign) | blockers={len(proof['blockers'])}")
        for b in proof["blockers"]:
            print(f"  - {b}")
        return 0
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())

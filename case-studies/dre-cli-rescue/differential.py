#!/usr/bin/env python3
"""Differential check comparing before/dre.py (2,326-line monolith) vs modular dre_cli."""
from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
BEFORE_CLI = CS_ROOT / "before" / "dre.py"
AFTER_CLI = (CS_ROOT / "after_cli" / "dre.py") if (CS_ROOT / "after_cli" / "dre.py").is_file() else (REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py")

sys.path.insert(0, str(CS_ROOT))
import oracle  # noqa: E402


def _cli(cli_path: Path, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    if os.environ.get("DRE_FAST_ORACLE") == "1":
        return oracle._cli(cli_path, args, cwd)
    return subprocess.run([sys.executable, str(cli_path), *args], cwd=str(cwd), shell=False, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=60)


def _check_approved_changes() -> dict[str, dict]:
    out: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="dre-cli-diff-") as td:
        base = Path(td)

        # C1: quickstart generates runnable starter harness
        def _c1(cli_path: Path, sub: str) -> bool:
            r = base / f"c1_{sub}"
            (r / "legacy_mod").mkdir(parents=True)
            (r / "legacy_mod" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            _cli(cli_path, ["quickstart", str(r / "legacy_mod")], r)
            return _cli(cli_path, ["run", "baseline_old"], r).returncode == 0

        out["C1_runnable_quickstart_harness"] = {"before": _c1(BEFORE_CLI, "b"), "after": _c1(AFTER_CLI, "a")}

        # C2: audit-commands flags python3 -c / node -e / network / file-write one-liners
        def _c2(cli_path: Path, sub: str) -> bool:
            r = base / f"c2_{sub}"
            (r / "old").mkdir(parents=True)
            (r / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            _cli(cli_path, ["init", "--name", "a", "--old-core", "old", "--new-core", "new"], r)
            (r / ".dre" / "commands.json").write_text(json.dumps({
                "py_inline": {"cmd": ["python3", "-c", "print(1)"]},
                "node_inline": {"cmd": ["node", "-e", "console.log(1)"]},
                "py_net": {"cmd": ["python3", "x.py", "urllib.request.urlopen"]},
                "fs_write": {"cmd": ["node", "x.mjs", "fs.writeFileSync"]},
            }), encoding="utf-8")
            res = _cli(cli_path, ["audit-commands", "--strict", "--json"], r)
            sources = {f["source"] for f in json.loads(res.stdout).get("findings", [])} if res.stdout.strip() else set()
            return len(sources) == 4 and res.returncode == 1

        out["C2_audit_inline_net_fs_oneliners"] = {"before": _c2(BEFORE_CLI, "b"), "after": _c2(AFTER_CLI, "a")}

        # C3: JS/TS ESM/CJS/dynamic import firewall
        def _c3(cli_path: Path, sub: str) -> bool:
            r = base / f"c3_{sub}"
            (r / "legacy_js").mkdir(parents=True)
            (r / "legacy_js" / "calc.js").write_text("export const x = 1;\n", encoding="utf-8")
            (r / "core_js").mkdir()
            (r / "core_js" / "calc.js").write_text("import { x } from '../legacy_js/calc.js';\nexport const y = x;\n", encoding="utf-8")
            _cli(cli_path, ["init", "--name", "js", "--old-core", "legacy_js", "--new-core", "core_js", "--forbidden-module", "legacy_js"], r)
            return _cli(cli_path, ["firewall"], r).returncode == 1

        out["C3_jsts_import_firewall"] = {"before": _c3(BEFORE_CLI, "b"), "after": _c3(AFTER_CLI, "a")}

        # C4: JS/TS hotspot scan & package.json stack detection
        def _c4(cli_path: Path, sub: str) -> bool:
            r = base / f"c4_{sub}"
            (r / "src").mkdir(parents=True)
            (r / "package.json").write_text(json.dumps({"type": "module", "devDependencies": {"vitest": "^2.0.0"}, "scripts": {"test": "vitest run"}}), encoding="utf-8")
            lines = ["export function big(x) {"] + [f"  if (x === {i}) {{ if (x > -1) {{ if (x < 99) {{ return {i}; }} }} }}" for i in range(8)] + ["}"]
            (r / "src" / "app.ts").write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = _cli(cli_path, ["scan", str(r / "src"), "--json"], r)
            data = json.loads(res.stdout) if res.returncode == 0 else {}
            return "vitest" in data.get("stack", {}).get("test_runner_hints", []) and any(h["name"] == "big" for h in data.get("hotspots", []))

        out["C4_jsts_hotspots_and_stack"] = {"before": _c4(BEFORE_CLI, "b"), "after": _c4(AFTER_CLI, "a")}

        # C5: tier-aware lite proof passes without benchmark/extension
        def _c5(cli_path: Path, sub: str) -> bool:
            r = base / f"c5_{sub}"
            (r / "old").mkdir(parents=True)
            (r / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (r / "new").mkdir()
            (r / "new" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (r / "ok.py").write_text("print('ok')\n", encoding="utf-8")
            (r / "nc.py").write_text("import json\nprint(json.dumps({'mutation_detected': True, 'baseline_exit_code': 0, 'mutated_exit_code': 1, 'oracle_command': ['ok.py']}))\n", encoding="utf-8")
            _cli(cli_path, ["init", "--name", "lt", "--tier", "lite", "--old-core", "old", "--new-core", "new"], r)
            _cli(cli_path, ["archive"], r)
            (r / ".dre" / "commands.json").write_text(json.dumps({
                "baseline_old": {"cmd": [sys.executable, "ok.py"]},
                "baseline_new": {"cmd": [sys.executable, "ok.py"]},
                "differential": {"cmd": [sys.executable, "ok.py"]},
                "negative_control": {"cmd": [sys.executable, "nc.py"]},
            }), encoding="utf-8")
            for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
                _cli(cli_path, ["run", nm], r)
            (r / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")
            res = _cli(cli_path, ["proof", "--no-rerun"], r)
            return res.returncode == 0 and "LITE_PASS" in res.stdout

        out["C5_tier_aware_lite_proof"] = {"before": _c5(BEFORE_CLI, "b"), "after": _c5(AFTER_CLI, "a")}

        # C6: rerun-log content validation rejects fake prose log
        def _c6(cli_path: Path, sub: str) -> bool:
            r = base / f"c6_{sub}"
            (r / "old").mkdir(parents=True)
            (r / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (r / "new").mkdir()
            (r / "new" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (r / "ok.py").write_text("print('ok')\n", encoding="utf-8")
            (r / "nc.py").write_text("import json\nprint(json.dumps({'mutation_detected': True, 'baseline_exit_code': 0, 'mutated_exit_code': 1, 'oracle_command': ['ok.py']}))\n", encoding="utf-8")
            (r / "fake.log").write_text("totally legit rerun bro, looks great\n", encoding="utf-8")
            _cli(cli_path, ["init", "--name", "rl", "--tier", "lite", "--old-core", "old", "--new-core", "new", "--operator", "op", "--builder", "b", "--verifier", "v"], r)
            _cli(cli_path, ["archive"], r)
            (r / ".dre" / "commands.json").write_text(json.dumps({
                "baseline_old": {"cmd": [sys.executable, "ok.py"]},
                "baseline_new": {"cmd": [sys.executable, "ok.py"]},
                "differential": {"cmd": [sys.executable, "ok.py"]},
                "negative_control": {"cmd": [sys.executable, "nc.py"]},
            }), encoding="utf-8")
            for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
                _cli(cli_path, ["run", nm], r)
            (r / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")
            _cli(cli_path, ["proof", "--no-rerun"], r)
            rv = _cli(cli_path, ["verify", "--by", "v", "--method", "check", "--rerun-log", str(r / "fake.log"), "--confirm-independent"], r)
            return rv.returncode == 1

        out["C6_rerun_log_content_verification"] = {"before": _c6(BEFORE_CLI, "b"), "after": _c6(AFTER_CLI, "a")}

        # C7: doctor/next single-next-command guidance
        def _c7(cli_path: Path, sub: str) -> bool:
            r = base / f"c7_{sub}"
            r.mkdir()
            rd = _cli(cli_path, ["doctor", "--json"], r)
            rn = _cli(cli_path, ["next", "--json"], r)
            return rd.returncode == 0 and rn.returncode == 0 and "command" in json.loads(rn.stdout)

        out["C7_doctor_and_next_guidance"] = {"before": _c7(BEFORE_CLI, "b"), "after": _c7(AFTER_CLI, "a")}
    return out


def main() -> int:
    if os.environ.get("DRE_FAST_ORACLE") == "1":
        # Run in-process sequentially so os.chdir & dre_cli module swaps stay deterministic.
        r_b = subprocess.run([sys.executable, str(CS_ROOT / "oracle.py"), "--impl", "before"], cwd=str(CS_ROOT), text=True, capture_output=True, timeout=120)
        r_a = subprocess.run([sys.executable, str(CS_ROOT / "oracle.py"), "--impl", "after"], cwd=str(CS_ROOT), text=True, capture_output=True, timeout=120)
        before_p = json.loads(r_b.stdout)["cases"]
        after_p = json.loads(r_a.stdout)["cases"]
        changes = _check_approved_changes()
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_before = pool.submit(oracle.run_preserve_checks, BEFORE_CLI)
            f_after = pool.submit(oracle.run_preserve_checks, AFTER_CLI)
            f_changes = pool.submit(_check_approved_changes)
            before_p = f_before.result()
            after_p = f_after.result()
            changes = f_changes.result()
    unexplained = []
    matched_preserve = 0
    for k in sorted(before_p):
        if before_p[k]["ok"] and after_p[k]["ok"]:
            matched_preserve += 1
        else:
            unexplained.append({"case": k, "before": before_p[k], "after": after_p[k]})

    approved_ok = sum(1 for v in changes.values() if v["after"])
    for k, v in changes.items():
        if not v["after"]:
            unexplained.append({"case": k, "reason": "approved change failed in after", **v})

    report = {
        "total_cases": len(before_p) + len(changes),
        "matched_preserve": matched_preserve,
        "approved_change_total": approved_ok,
        "approved_changes": changes,
        "unexplained_diffs": unexplained,
    }
    print(json.dumps(report))
    return 0 if not unexplained else 1


if __name__ == "__main__":
    raise SystemExit(main())

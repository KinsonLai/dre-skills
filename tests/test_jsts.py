#!/usr/bin/env python3
"""Tests for first-class JS/TS import firewall, hotspot scan, stack detection, and runnable starter harness."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRE = ROOT / "skills" / "dre" / "scripts" / "dre.py"


def run_dre(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DRE), *args],
        cwd=str(cwd),
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=120,
    )


class JsTsSupportTests(unittest.TestCase):
    def test_jsts_stack_detection_and_hotspot_scan(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            src = repo / "src" / "legacy_billing"
            src.mkdir(parents=True)
            (repo / "package.json").write_text(json.dumps({
                "name": "demo-ts",
                "type": "module",
                "scripts": {"test": "vitest run"},
                "devDependencies": {"typescript": "^5.0.0", "vitest": "^2.0.0"},
            }), encoding="utf-8")
            (repo / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
            lines = ["export function calcTotal(items) {"]
            for i in range(8):
                lines.append(f"  if (items.length === {i}) {{ if (i > -1) {{ if (items) {{ return {i}; }} }} }}")
            lines.append("}")
            (src / "pricing.ts").write_text("// TODO: verify rounding\n" + "\n".join(lines) + "\n", encoding="utf-8")

            cp = run_dre(["scan", str(src), "--json"], repo)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["stack"]["primary_language"], "typescript")
            self.assertEqual(data["stack"]["js_ts"]["module_system"], "esm")
            self.assertEqual(data["stack"]["js_ts"]["package_manager"], "pnpm")
            self.assertTrue(data["stack"]["js_ts"]["has_typescript"])
            self.assertIn("vitest", data["stack"]["test_runner_hints"])
            self.assertEqual(data["marker_count"], 1)
            self.assertTrue(any(h["name"] == "calcTotal" for h in data["hotspots"]))

    def test_jsts_firewall_catches_esm_cjs_dynamic_and_allows_comments(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "src" / "legacy_calc").mkdir(parents=True)
            (work / "src" / "legacy_calc" / "index.js").write_text("export const rate = 0.08;\n", encoding="utf-8")
            (work / "src" / "calc").mkdir(parents=True)
            target = work / "src" / "calc" / "index.ts"
            target.write_text(
                "// Replaces legacy_calc safely\n"
                "/* Multi-line comment mentioning require('../legacy_calc') */\n"
                "export const note = 'migrated from legacy_calc';\n"
                "export function total(x: number) { return x; }\n",
                encoding="utf-8",
            )
            cp = run_dre([
                "init", "--name", "js-fw", "--tier", "lite",
                "--old-core", "src/legacy_calc", "--new-core", "src/calc",
                "--forbidden-module", "legacy_calc",
            ], work)
            self.assertEqual(cp.returncode, 0, cp.stderr)

            clean = run_dre(["firewall"], work)
            self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)

            bypasses = [
                "import { rate } from '../legacy_calc/index.js';\n",
                "import type { Rate } from '../legacy_calc';\n",
                "import '../legacy_calc/index.js';\n",
                "export { rate } from '../legacy_calc/index';\n",
                "export * from '../legacy_calc';\n",
                "import {\n  rate,\n} from '../legacy_calc/index.js';\n",
                "const old = require('../legacy_calc/index.js');\n",
                "const old = require('../leg' + 'acy_calc');\n",
                "const r = require; const old = r('../legacy_calc');\n",
                "const old = module.require('../legacy_calc');\n",
                "const mod = await import('../legacy_calc/index.js');\n",
                "const mod = await import('../leg' + 'acy_calc');\n",
                "const name = getMod(); const mod = await import(name);\n",
                "eval('1 + 1');\n",
                "const fn = new Function('return 1');\n",
            ]
            # Keep one real CLI subprocess check plus fast direct checks for all 15 bypasses.
            sys.path.insert(0, str(ROOT / "skills" / "dre" / "scripts"))
            from dre_cli.common import load_config  # noqa: E402
            from dre_cli.firewall import check_firewall  # noqa: E402
            cfg_fw = load_config(work)
            for idx, snippet in enumerate(bypasses):
                target.write_text(snippet, encoding="utf-8")
                if idx == 0:
                    fw = run_dre(["firewall"], work)
                    self.assertEqual(fw.returncode, 1, f"JS/TS firewall missed bypass:\n{snippet}\nstdout:{fw.stdout}")
                else:
                    ok_fw, errs_fw = check_firewall(work, cfg_fw)
                    self.assertFalse(ok_fw, f"JS/TS firewall missed bypass:\n{snippet}\nerrs:{errs_fw}")

    @unittest.skipUnless(shutil.which("node"), "node runtime not available")
    def test_jsts_quickstart_generates_immediately_runnable_harness(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            mod = repo / "src" / "legacy_pricing"
            mod.mkdir(parents=True)
            (repo / "package.json").write_text(json.dumps({"name": "js-qs", "type": "module"}), encoding="utf-8")
            (mod / "calc.mjs").write_text(
                "// HACK: flat discount cap\n"
                "export function total(price, qty) { return price * qty; }\n"
                "export const TAX_RATE = 0.08;\n",
                encoding="utf-8",
            )
            qs = run_dre(["quickstart", str(mod)], repo)
            self.assertEqual(qs.returncode, 0, qs.stdout + qs.stderr)
            self.assertIn("JS/TS (.mjs) starter created", qs.stdout)
            self.assertIn("CUSTOM_CASES in .dre/starter/oracle.mjs", qs.stdout)

            # Audit must be clean (zero node -e / python3 -c / network / file-write one-liners).
            au = run_dre(["audit-commands", "--strict"], repo)
            self.assertEqual(au.returncode, 0, au.stdout + au.stderr)

            # All starter oracle/control/diff checks execute immediately and exit 0.
            # bench/structure run cleanly without crashing and honestly report not_proven/unchanged until new_core exists.
            for cmd in ("baseline_old", "negative_control", "baseline_new", "differential"):
                r = run_dre(["run", cmd], repo)
                self.assertEqual(r.returncode, 0, f"{cmd} failed: {r.stdout}\n{r.stderr}")
            bench_cp = run_dre(["bench"], repo)
            self.assertIn(bench_cp.returncode, (0, 1), bench_cp.stderr)
            self.assertIn("BENCH", bench_cp.stdout)
            struct_cp = run_dre(["structure"], repo)
            self.assertEqual(struct_cp.returncode, 1, struct_cp.stderr)
            self.assertIn("unchanged", struct_cp.stdout)
            direct_b = subprocess.run(["node", str(repo / ".dre" / "starter" / "bench.mjs"), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            direct_m = subprocess.run(["node", str(repo / ".dre" / "starter" / "metrics.mjs"), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            self.assertEqual(direct_b.returncode, 0, direct_b.stderr)
            self.assertEqual(direct_m.returncode, 0, direct_m.stderr)
            self.assertIn("p50_ms", json.loads(direct_b.stdout))
            self.assertIn("core_loc", json.loads(direct_m.stdout))

            # Proof must refuse to certify unedited starter checks.
            pf = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(pf.returncode, 1)
            self.assertIn("starter", pf.stdout)

            # doctor/next point to one clear next command.
            nx = run_dre(["next", "--json"], repo)
            self.assertEqual(nx.returncode, 0, nx.stderr)
            self.assertIn("command", json.loads(nx.stdout))

    @unittest.skipUnless(shutil.which("node"), "node runtime not available")
    def test_jsts_nested_negative_control_and_semantic_mutation(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            nested = repo / "src" / "legacy_nested" / "deep" / "sub"
            nested.mkdir(parents=True)
            (repo / "package.json").write_text(json.dumps({"name": "js-nested", "type": "module"}), encoding="utf-8")
            # Intentionally NO top-level JS files under src/legacy_nested/.
            (nested / "calc.mjs").write_text(
                "export function total(price, qty) { return price * qty; }\n",
                encoding="utf-8",
            )
            qs = run_dre(["quickstart", str(repo / "src" / "legacy_nested")], repo)
            self.assertEqual(qs.returncode, 0, qs.stdout + qs.stderr)

            # Confirm zero magic-string bypasses remain in starter templates.
            oracle_js = (repo / ".dre" / "starter" / "oracle.mjs").read_text(encoding="utf-8")
            nc_js = (repo / ".dre" / "starter" / "negative_control.mjs").read_text(encoding="utf-8")
            self.assertNotIn("__DRE_BROKEN_MUTATION__", oracle_js)
            self.assertNotIn("__DRE_BROKEN_MUTATION__", nc_js)

            # Smoke negative control must walk recursively without crashing.
            r_nc = run_dre(["run", "negative_control"], repo)
            self.assertEqual(r_nc.returncode, 0, r_nc.stdout + r_nc.stderr)
            res = json.loads((repo / ".dre" / "results.json").read_text(encoding="utf-8"))
            nc_log = (repo / res["negative_control"]["log"]).read_text(encoding="utf-8")
            nc_smoke = json.loads(nc_log.split("--- stdout ---\n", 1)[1].split("\n--- stderr ---", 1)[0].strip().splitlines()[-1])
            self.assertEqual(nc_smoke["mutation_kind"], "starter_smoke")
            self.assertFalse(nc_smoke["semantic_domain_mutation"])

            # Removing "starter": true WITHOUT filling CUSTOM_CASES must STILL be rejected by proof!
            cmds_path = repo / ".dre" / "commands.json"
            cmds = json.loads(cmds_path.read_text(encoding="utf-8"))
            for entry in cmds.values():
                entry.pop("starter", None)
            cmds_path.write_text(json.dumps(cmds, indent=2), encoding="utf-8")
            bad_pf = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(bad_pf.returncode, 1)
            self.assertIn("starter_smoke", bad_pf.stdout)

            # Fill CUSTOM_CASES targeting nested deep/sub/calc.mjs -> real semantic domain mutation!
            oracle_path = repo / ".dre" / "starter" / "oracle.mjs"
            oracle_path.write_text(
                oracle_js.replace(
                    'export const CUSTOM_CASES = [\n  // { name: "basic", file: "calc.mjs", fn: "total", args: [100], expect: 100 },\n];',
                    'export const CUSTOM_CASES = [\n  { name: "nested_total", file: "deep/sub/calc.mjs", fn: "total", args: [25, 4], expect: 100 },\n];',
                ),
                encoding="utf-8",
            )
            new_nested = repo / "src" / "nested" / "deep" / "sub"
            new_nested.mkdir(parents=True)
            (new_nested / "calc.mjs").write_text("export function total(a, b) { return a * b; }\n", encoding="utf-8")
            for fn in ("benchmark.json", "structure.json"):
                p = repo / ".dre" / fn
                d = json.loads(p.read_text(encoding="utf-8"))
                d.pop("starter", None)
                p.write_text(json.dumps(d, indent=2), encoding="utf-8")

            self.assertEqual(run_dre(["archive"], repo).returncode, 0)
            for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
                cp = run_dre(["run", nm], repo)
                self.assertEqual(cp.returncode, 0, f"{nm} failed:\n{cp.stdout}\n{cp.stderr}")

            res2 = json.loads((repo / ".dre" / "results.json").read_text(encoding="utf-8"))
            nc_log2 = (repo / res2["negative_control"]["log"]).read_text(encoding="utf-8")
            nc_real = json.loads(nc_log2.split("--- stdout ---\n", 1)[1].split("\n--- stderr ---", 1)[0].strip().splitlines()[-1])
            self.assertEqual(nc_real["mutation_kind"], "semantic_domain")
            self.assertTrue(nc_real["semantic_domain_mutation"])
            self.assertEqual(nc_real["failing_cases"], ["nested_total"])

            (repo / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")
            (repo / ".dre" / "ledger.jsonl").write_text("", encoding="utf-8")
            pf_ok = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(pf_ok.returncode, 0, pf_ok.stdout + pf_ok.stderr)
            self.assertIn("LITE_PASS", pf_ok.stdout)

    @unittest.skipUnless(shutil.which("node"), "node runtime not available")
    def test_jsts_ts_and_tsx_runner_detection(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            mod = repo / "src" / "legacy_ui"
            mod.mkdir(parents=True)
            (repo / "package.json").write_text(json.dumps({"name": "tsx-qs", "type": "module"}), encoding="utf-8")
            for i in range(6):
                (mod / f"util{i}.ts").write_text(f"export function f{i}(x: number): number {{ return x + {i}; }}\n" * 4, encoding="utf-8")
            (mod / "Widget.tsx").write_text("export function Widget() { return <div>hi</div>; }\n", encoding="utf-8")

            qs = run_dre(["quickstart", str(mod)], repo)
            self.assertEqual(qs.returncode, 0, qs.stdout + qs.stderr)
            self.assertIn(".tsx detected", qs.stdout)
            dre_readme = (repo / ".dre" / "README.md").read_text(encoding="utf-8")
            self.assertIn("TSX Runner Note", dre_readme)

            # oracle.mjs reports detected ts/tsx counts and runner info.
            o_cp = subprocess.run(["node", str(repo / ".dre" / "starter" / "oracle.mjs"), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            self.assertEqual(o_cp.returncode, 0, o_cp.stderr)
            info = json.loads(o_cp.stdout)
            self.assertEqual(info["ts_files_detected"], 6)
            self.assertEqual(info["tsx_files_detected"], 1)
            self.assertIn("ts_runner", info)

            # CUSTOM_CASES targeting .tsx gives actionable runner guidance instead of raw SyntaxError.
            oracle_path = repo / ".dre" / "starter" / "oracle.mjs"
            o_src = oracle_path.read_text(encoding="utf-8")
            oracle_path.write_text(
                o_src.replace(
                    'export const CUSTOM_CASES = [\n  // { name: "basic", file: "calc.mjs", fn: "total", args: [100], expect: 100 },\n];',
                    'export const CUSTOM_CASES = [\n  { name: "widget", file: "Widget.tsx", fn: "Widget", args: [], expect: null },\n];',
                ),
                encoding="utf-8",
            )
            bad_tsx = subprocess.run(["node", str(oracle_path), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            self.assertNotEqual(bad_tsx.returncode, 0)
            self.assertIn("npx tsx", bad_tsx.stderr)

    @unittest.skipUnless(shutil.which("node"), "node runtime not available")
    def test_jsts_empty_dir_negative_control_no_crash(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            mod = repo / "src" / "legacy_empty"
            mod.mkdir(parents=True)
            (repo / "package.json").write_text(json.dumps({"name": "empty-js", "type": "module"}), encoding="utf-8")
            (mod / "temp.mjs").write_text("export const x = 1;\n", encoding="utf-8")
            self.assertEqual(run_dre(["quickstart", str(mod)], repo).returncode, 0)
            (mod / "temp.mjs").unlink()
            nc = run_dre(["run", "negative_control"], repo)
            self.assertNotEqual(nc.returncode, 0)
            res = json.loads((repo / ".dre" / "results.json").read_text(encoding="utf-8"))
            log_text = (repo / res["negative_control"]["log"]).read_text(encoding="utf-8")
            self.assertNotIn("ERR_INVALID_ARG_TYPE", log_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

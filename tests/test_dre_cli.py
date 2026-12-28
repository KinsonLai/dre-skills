#!/usr/bin/env python3
"""Tests for skills/dre/scripts/dre.py safety, quickstart, firewall, blast-radius snapshot, and proof gates."""
from __future__ import annotations

import ast
import json
import os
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


class DreCliTests(unittest.TestCase):
    _demo_tmp: tempfile.TemporaryDirectory[str]
    _demo_fixture: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._demo_tmp = tempfile.TemporaryDirectory(prefix="dre-cli-shared-demo-")
        cls._demo_fixture = Path(cls._demo_tmp.name) / "demo"
        cmd = [sys.executable, str(ROOT / "demo" / "run_demo.py"), "--workdir", str(cls._demo_fixture)]
        if os.environ.get("DRE_FULL_TESTS") != "1":
            cmd.append("--fast")
        cp = subprocess.run(cmd, text=True, capture_output=True, timeout=180)
        if cp.returncode != 0:
            cls._demo_tmp.cleanup()
            raise RuntimeError(f"shared demo setup failed:\n{cp.stdout}\n{cp.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._demo_tmp.cleanup()

    def test_cli_help_and_scan_detects_hotspots_and_language_without_init(self):
        hlp = run_dre(["--help"], ROOT)
        self.assertEqual(hlp.returncode, 0, hlp.stderr)
        self.assertIn("bootstrap 95% CI", hlp.stdout)
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "messy"
            src.mkdir()
            lines = ["def bloated(x):"] + [f"    if x == {i}:\n        if x > -1:\n            if x < 99:\n                return {i}" for i in range(8)]
            (src / "calc.py").write_text("# HACK: preserve negative zero quirk\n" + "\n".join(lines) + "\n", encoding="utf-8")
            out_file = Path(td) / "candidates.jsonl"
            cp = run_dre(["scan", str(src), "--out", str(out_file), "--json"], Path(td))
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["marker_count"], 1)
            self.assertEqual(data["stack"]["primary_language"], "python")
            self.assertTrue(any(h["name"] == "bloated" for h in data["hotspots"]))
            self.assertTrue(out_file.is_file())

    def test_quickstart_generates_complete_safe_scaffold(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            mod = repo / "src" / "legacy_billing"
            mod.mkdir(parents=True)
            (mod / "calc.py").write_text("# TODO: verify rounding rule\ndef total(x):\n    return x\n", encoding="utf-8")
            (repo / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

            dry = run_dre(["quickstart", str(mod), "--dry-run"], repo)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((repo / ".dre").exists())

            cp = run_dre(["quickstart", str(mod)], repo)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            dre = repo / ".dre"
            for fname in (
                "config.json", "commands.json", "ledger.jsonl", "decisions.jsonl",
                "conformance.json", "benchmark.json", "structure.json", "extension.json",
                "rollback.json", "README.md",
            ):
                self.assertTrue((dre / fname).is_file(), f"missing {fname}")

            cfg = json.loads((dre / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["core"]["old_paths"], ["src/legacy_billing"])
            self.assertEqual(cfg["core"]["new_paths"], ["src/billing"])
            self.assertIn("pytest", cfg["stack"]["test_runner_hints"])

            # Pre-seeded ledger must be open/E0 (never falsely covered).
            ledger = [json.loads(ln) for ln in (dre / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(ledger), 1)
            self.assertEqual(ledger[0]["status"], "open")
            self.assertEqual(ledger[0]["evidence"], "E0")

            # Starter harness exists, passes audit-commands --strict, and executes immediately.
            for sf in ("oracle.py", "negative_control.py", "differential.py", "bench.py", "metrics.py"):
                self.assertTrue((dre / "starter" / sf).is_file(), f"missing starter/{sf}")
            self.assertEqual(run_dre(["audit-commands", "--strict"], repo).returncode, 0)
            # Starter harness executes immediately (no exit-2 unconfigured cliff).
            # bench/structure honestly report not_proven/unchanged (exit 1) when new_core does not exist yet!
            for cmd in ("baseline_old", "negative_control", "baseline_new", "differential"):
                res = run_dre(["run", cmd], repo)
                self.assertEqual(res.returncode, 0, f"{cmd} failed: {res.stdout}\n{res.stderr}")
            bench_cp = run_dre(["bench"], repo)
            self.assertIn(bench_cp.returncode, (0, 1), bench_cp.stderr)
            self.assertIn("BENCH", bench_cp.stdout)
            struct_cp = run_dre(["structure"], repo)
            self.assertEqual(struct_cp.returncode, 1, struct_cp.stderr)
            self.assertIn("unchanged", struct_cp.stdout)
            self.assertNotIn("R=inf", struct_cp.stdout)
            direct_b = subprocess.run([sys.executable, str(dre / "starter" / "bench.py"), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            direct_m = subprocess.run([sys.executable, str(dre / "starter" / "metrics.py"), "--impl", "old"], cwd=str(repo), text=True, capture_output=True, timeout=30)
            self.assertEqual(direct_b.returncode, 0, direct_b.stderr)
            self.assertEqual(direct_m.returncode, 0, direct_m.stderr)
            self.assertIn("p50_ms", json.loads(direct_b.stdout))
            self.assertIn("core_loc", json.loads(direct_m.stdout))

            # Proof must refuse to certify unedited starter checks even when smoke checks exit 0.
            pf = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(pf.returncode, 1)
            self.assertIn("starter", pf.stdout)

    def test_init_blocks_overlap_and_strict_same_roles(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "old").mkdir()
            (work / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            self.assertNotEqual(run_dre(["init", "--name", "ov", "--old-core", "old", "--new-core", "old/sub"], work).returncode, 0)
            self.assertNotEqual(run_dre([
                "init", "--name", "same", "--tier", "strict",
                "--old-core", "old", "--new-core", "new",
                "--operator", "op", "--builder", "b", "--verifier", "b",
            ], work).returncode, 0)
            self.assertNotEqual(run_dre([
                "init", "--name", "same2", "--tier", "strict",
                "--old-core", "old", "--new-core", "new",
                "--operator", "op", "--builder", "b", "--verifier", "op",
            ], work).returncode, 0)

    def test_shell_disabled_by_default_and_audit_commands(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "old").mkdir()
            (work / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            self.assertEqual(run_dre(["init", "--name", "sh", "--old-core", "old", "--new-core", "new"], work).returncode, 0)
            (work / "ok_stub.py").write_text("print('ok')\n", encoding="utf-8")
            cmds = {
                "str_no_opt": {"cmd": "echo hi"},
                "str_with_opt": {"cmd": "echo hi", "shell": True},
                "argv_ok": {"cmd": [sys.executable, "ok_stub.py"]},
                "py_inline": {"cmd": ["python3", "-c", "print(1)"]},
                "node_inline": {"cmd": ["node", "-e", "console.log(1)"]},
                "net_oneliner": {"cmd": [sys.executable, "ok_stub.py", "urllib.request.urlopen"]},
                "fs_oneliner": {"cmd": ["node", "ok_stub.mjs", "fs.writeFileSync"]},
                "risky": {"cmd": ["curl", "https://example.invalid"]},
                "escape": {"cmd": [sys.executable, "../escape.py"]},
            }
            (work / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")

            # String command without shell:true rejected.
            self.assertEqual(run_dre(["run", "str_no_opt"], work).returncode, 2)
            # String command WITH shell:true still rejected without --allow-shell.
            self.assertEqual(run_dre(["run", "str_with_opt"], work).returncode, 2)
            # Argv runs cleanly with shell_used=False.
            ok_cp = run_dre(["run", "argv_ok"], work)
            self.assertEqual(ok_cp.returncode, 0, ok_cp.stderr)
            results = json.loads((work / ".dre" / "results.json").read_text(encoding="utf-8"))
            self.assertFalse(results["argv_ok"]["shell_used"])
            # Explicit opt-in works and records shell_used=True.
            sh_cp = run_dre(["run", "str_with_opt", "--allow-shell"], work)
            self.assertEqual(sh_cp.returncode, 0, sh_cp.stderr)
            results = json.loads((work / ".dre" / "results.json").read_text(encoding="utf-8"))
            self.assertTrue(results["str_with_opt"]["shell_used"])

            # Audit catches shell:true, string cmd, inline -c/-e, network/file-write one-liners, curl, and parent traversal.
            audit = run_dre(["audit-commands", "--strict", "--json"], work)
            self.assertEqual(audit.returncode, 1)
            payload = json.loads(audit.stdout)
            sources = {f["source"] for f in payload["findings"]}
            for expected in (
                "commands.json:str_no_opt",
                "commands.json:str_with_opt",
                "commands.json:py_inline",
                "commands.json:node_inline",
                "commands.json:net_oneliner",
                "commands.json:fs_oneliner",
                "commands.json:risky",
                "commands.json:escape",
            ):
                self.assertIn(expected, sources)
            self.assertNotIn("commands.json:argv_ok", sources)

    def test_ast_firewall_catches_aliases_importlib_and_dynamic_bypasses(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "legacy").mkdir()
            (work / "legacy" / "mod.py").write_text("VAL = 1\n", encoding="utf-8")
            (work / "core").mkdir()
            (work / "core" / "mod.py").write_text('"""Replaces legacy behavior cleanly."""\nVAL = 2\n', encoding="utf-8")
            cp = run_dre([
                "init", "--name", "fw", "--tier", "lite",
                "--old-core", "legacy", "--new-core", "core",
                "--forbidden-module", "legacy",
            ], work)
            self.assertEqual(cp.returncode, 0, cp.stderr)

            # Docstring mentioning 'legacy' must NOT false-positive under AST module rule.
            clean = run_dre(["firewall", "--root", str(work)], ROOT)
            self.assertEqual(clean.returncode, 0, clean.stdout)
            self.assertIn("not a runtime sandbox", clean.stdout)

            bypass_snippets = [
                "import legacy\n",
                "import legacy as old\n",
                "from legacy.mod import VAL as V\n",
                "from . import legacy\n",
                "m = __import__('legacy')\n",
                "import importlib\nimportlib.import_module('legacy.mod')\n",
                "import importlib as il\nil.import_module('leg' + 'acy.mod')\n",
                "from importlib import import_module as im\nim('legacy')\n",
                "import importlib.util as u\nu.spec_from_file_location('x', 'legacy/mod.py')\n",
                "import runpy as rp\nrp.run_module('legacy')\n",
                "import sys as s\nx = s.modules['legacy']\n",
                "exec('x = 1')\n",
                "fn = getattr(__builtins__, '__import__')\n",
            ]
            # Keep one real CLI subprocess check plus fast direct checks for all 13 bypasses.
            sys.path.insert(0, str(ROOT / "skills" / "dre" / "scripts"))
            from dre_cli.common import load_config  # noqa: E402
            from dre_cli.firewall import check_firewall  # noqa: E402
            cfg_fw = load_config(work)
            for idx, snippet in enumerate(bypass_snippets):
                (work / "core" / "mod.py").write_text(snippet, encoding="utf-8")
                if idx == 0:
                    fw = run_dre(["--root", str(work), "firewall"], ROOT)
                    self.assertEqual(fw.returncode, 1, f"AST firewall missed bypass:\n{snippet}\nstdout:{fw.stdout}")
                else:
                    ok_fw, errs_fw = check_firewall(work, cfg_fw)
                    self.assertFalse(ok_fw, f"AST firewall missed bypass:\n{snippet}\nerrs:{errs_fw}")

    def test_firewall_symlinked_root_no_false_escape_but_real_escape_blocked(self):
        # macOS temp dirs (/var -> /private/var) and Windows 8.3 temp paths
        # reach check_firewall unresolved while files resolve; that must not
        # false-positive, but a core symlink pointing outside still fails.
        sys.path.insert(0, str(ROOT / "skills" / "dre" / "scripts"))
        from dre_cli.firewall import check_firewall  # noqa: E402
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            (work / "old").mkdir(parents=True)
            (work / "new").mkdir()
            (work / "old" / "a.go").write_text("// old\n", encoding="utf-8")
            (work / "new" / "a.go").write_text("package core\n", encoding="utf-8")
            cfg = {"core": {"old_paths": ["old"], "new_paths": ["new"],
                            "forbidden_modules": [], "forbidden_patterns": ["legacy"]}}
            link = Path(td) / "link-proj"
            try:
                link.symlink_to(work, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            ok, errs = check_firewall(link, cfg)
            self.assertTrue(ok, f"symlinked root false-positived: {errs}")
            outside = Path(td) / "outside.go"
            outside.write_text("package evil\n", encoding="utf-8")
            (work / "new" / "evil.go").symlink_to(outside)
            ok2, errs2 = check_firewall(link, cfg)
            self.assertFalse(ok2, "real symlink escape was not blocked")
            self.assertTrue(errs2)

    def test_pack_verifier_preserves_blast_radius_without_git(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "repo"
            work.mkdir()
            subprocess.run(["git", "init"], cwd=str(work), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(work), check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(work), check=True)
            subprocess.run(["git", "config", "core.autocrlf", "false"], cwd=str(work), check=True)
            (work / "slice").mkdir()
            (work / "other").mkdir()
            (work / "slice" / "a.py").write_text("x = 1\n", encoding="utf-8")
            (work / "other" / "b.py").write_text("y = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(work), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(work), check=True, capture_output=True)

            cp = run_dre([
                "init", "--name", "partial-t", "--mode", "partial", "--tier", "standard",
                "--old-core", "slice/a.py", "--new-core", "new_slice",
                "--allowed-path", "new_slice", "--allowed-path", "slice",
            ], work)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            (work / "slice" / "a.py").write_text("x = 2\n", encoding="utf-8")
            self.assertEqual(run_dre(["blast-radius"], work).returncode, 0)

            packet = Path(td) / "packet"
            pk = run_dre(["pack-verifier", "--out", str(packet), "--force"], work)
            self.assertEqual(pk.returncode, 0, pk.stderr)
            # Must NOT ship .git, and must NOT mutate original repo .dre/.
            self.assertFalse((packet / ".git").exists())
            self.assertFalse((work / ".dre" / "blast-radius-snapshot.json").exists())
            self.assertTrue((packet / ".dre" / "blast-radius-snapshot.json").is_file())

            # Inside packet (no .git), allowed edit passes.
            self.assertEqual(run_dre(["blast-radius", "--root", str(packet)], ROOT).returncode, 0)

            # Leaked modification, addition, and deletion outside allowed_paths all FAIL.
            (packet / "other" / "b.py").write_text("y = 999\n", encoding="utf-8")
            bad = run_dre(["blast-radius", "--root", str(packet)], ROOT)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("other/b.py", bad.stdout)

            # Tampering with snapshot digest is caught.
            snap_path = packet / ".dre" / "blast-radius-snapshot.json"
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            snap["base_files"]["other/b.py"] = "0" * 64
            snap_path.write_text(json.dumps(snap), encoding="utf-8")
            tampered = run_dre(["blast-radius", "--root", str(packet)], ROOT)
            self.assertEqual(tampered.returncode, 1)
            self.assertIn("tampered", tampered.stdout)

    def test_negative_control_free_text_and_fake_exit0_rejected_by_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            shutil.copytree(self._demo_fixture, work)

            # Overwrite negative_control with a fake exit-0 script that emits no oracle failure JSON.
            cmds_path = work / ".dre" / "commands.json"
            cmds = json.loads(cmds_path.read_text(encoding="utf-8"))
            cmds["negative_control"] = {"cmd": [sys.executable, "-c", "print('trust me bro')"]}
            cmds_path.write_text(json.dumps(cmds), encoding="utf-8")
            self.assertEqual(run_dre(["run", "negative_control"], work).returncode, 0)
            proof_bad = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(proof_bad.returncode, 1)
            self.assertIn("negative_control", proof_bad.stdout)

            # JSON claiming mutated_exit_code == 0 must also fail proof.
            cmds["negative_control"] = {
                "cmd": [sys.executable, "-c", "import json; print(json.dumps({'mutation_detected': True, 'baseline_exit_code': 0, 'mutated_exit_code': 0, 'oracle_command': ['oracle.py']}))"]
            }
            cmds_path.write_text(json.dumps(cmds), encoding="utf-8")
            self.assertEqual(run_dre(["run", "negative_control"], work).returncode, 0)
            proof_bad2 = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(proof_bad2.returncode, 1)
            self.assertIn("mutated_exit_code", proof_bad2.stdout)

            # starter_smoke / syntax / semantic_domain_mutation:false evidence must also fail proof!
            for bad_payload in (
                {"mutation_detected": True, "mutation_kind": "starter_smoke", "semantic_domain_mutation": False, "baseline_exit_code": 0, "mutated_exit_code": 1, "oracle_command": ["oracle.py"], "failing_cases": ["starter_smoke_parse"], "summary": "smoke"},
                {"mutation_detected": True, "baseline_exit_code": 0, "mutated_exit_code": 1, "oracle_command": ["oracle.py"], "failing_cases": ["starter_smoke_mutation"], "summary": "checked"},
                {"mutation_detected": True, "mutation_kind": "syntax", "baseline_exit_code": 0, "mutated_exit_code": 1, "oracle_command": ["oracle.py"], "failing_cases": ["parse_error"], "summary": "syntax"},
            ):
                cmds["negative_control"] = {
                    "cmd": [sys.executable, "-c", f"import json; print(json.dumps({bad_payload!r}))"]
                }
                cmds_path.write_text(json.dumps(cmds), encoding="utf-8")
                self.assertEqual(run_dre(["run", "negative_control"], work).returncode, 0)
                proof_bad3 = run_dre(["proof", "--no-rerun"], work)
                self.assertEqual(proof_bad3.returncode, 1, f"proof accepted bad neg-ctrl: {bad_payload}")
                self.assertIn("negative_control", proof_bad3.stdout)

    def test_python_starter_multifile_relative_imports_and_semantic_mutation(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            old_pkg = repo / "src" / "legacy_pkg"
            (old_pkg / "sub").mkdir(parents=True)
            (old_pkg / "__init__.py").write_text("DEFAULT_RATE = 10\n", encoding="utf-8")
            (old_pkg / "helpers.py").write_text("def add_fee(x, fee):\n    return x + fee\n", encoding="utf-8")
            (old_pkg / "sub" / "__init__.py").write_text("", encoding="utf-8")
            (old_pkg / "sub" / "calc.py").write_text(
                "from .. import DEFAULT_RATE\n"
                "from ..helpers import add_fee\n\n"
                "def total(amount):\n"
                "    return add_fee(amount, DEFAULT_RATE)\n",
                encoding="utf-8",
            )
            (repo / "pyproject.toml").write_text("[project]\nname='rel-demo'\n", encoding="utf-8")
            qs = run_dre(["quickstart", str(old_pkg)], repo)
            self.assertEqual(qs.returncode, 0, qs.stdout + qs.stderr)

            # Removing "starter": true WITHOUT editing CUSTOM_CASES must STILL fail proof (starter_smoke rejected)!
            cmds_path = repo / ".dre" / "commands.json"
            cmds = json.loads(cmds_path.read_text(encoding="utf-8"))
            for entry in cmds.values():
                entry.pop("starter", None)
            cmds_path.write_text(json.dumps(cmds, indent=2), encoding="utf-8")
            for nm in ("baseline_old", "negative_control"):
                self.assertEqual(run_dre(["run", nm], repo).returncode, 0)
            bad_pf = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(bad_pf.returncode, 1)
            self.assertIn("starter_smoke", bad_pf.stdout)

            # Now populate CUSTOM_CASES targeting nested sub/calc.py (uses relative imports!).
            oracle_path = repo / ".dre" / "starter" / "oracle.py"
            o_src = oracle_path.read_text(encoding="utf-8")
            oracle_path.write_text(
                o_src.replace(
                    "CUSTOM_CASES: list[dict] = [\n    # {\"name\": \"basic\", \"file\": \"calc.py\", \"fn\": \"total\", \"args\": [100], \"kwargs\": {}, \"expect\": 100},\n]",
                    "CUSTOM_CASES: list[dict] = [\n    {\"name\": \"relative_total\", \"file\": \"sub/calc.py\", \"fn\": \"total\", \"args\": [100], \"kwargs\": {}, \"expect\": 110},\n]",
                ),
                encoding="utf-8",
            )
            # Confirm negative_control.py itself is valid Python and performs semantic domain mutation (not syntax error).
            nc_src = (repo / ".dre" / "starter" / "negative_control.py").read_text(encoding="utf-8")
            ast.parse(nc_src)

            # Build clean new package (independent copy with same relative-import contract).
            new_pkg = repo / "src" / "pkg"
            (new_pkg / "sub").mkdir(parents=True)
            (new_pkg / "__init__.py").write_text("FEE = 10\n", encoding="utf-8")
            (new_pkg / "helpers.py").write_text("def add_fee(a, b):\n    return a + b\n", encoding="utf-8")
            (new_pkg / "sub" / "__init__.py").write_text("", encoding="utf-8")
            (new_pkg / "sub" / "calc.py").write_text(
                "from .. import FEE\n"
                "from ..helpers import add_fee\n\n"
                "def total(amount):\n"
                "    return add_fee(amount, FEE)\n",
                encoding="utf-8",
            )
            for fn in ("benchmark.json", "structure.json"):
                p = repo / ".dre" / fn
                d = json.loads(p.read_text(encoding="utf-8"))
                d.pop("starter", None)
                p.write_text(json.dumps(d, indent=2), encoding="utf-8")

            self.assertEqual(run_dre(["archive"], repo).returncode, 0)
            for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
                cp = run_dre(["run", nm], repo)
                self.assertEqual(cp.returncode, 0, f"{nm} failed:\n{cp.stdout}\n{cp.stderr}")

            res = json.loads((repo / ".dre" / "results.json").read_text(encoding="utf-8"))
            nc_log = (repo / res["negative_control"]["log"]).read_text(encoding="utf-8")
            nc_json = json.loads(nc_log.split("--- stdout ---\n", 1)[1].split("\n--- stderr ---", 1)[0].strip().splitlines()[-1])
            self.assertEqual(nc_json["mutation_kind"], "semantic_domain")
            self.assertTrue(nc_json["semantic_domain_mutation"])
            self.assertEqual(nc_json["failing_cases"], ["relative_total"])

            (repo / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")
            (repo / ".dre" / "ledger.jsonl").write_text("", encoding="utf-8")
            pf = run_dre(["proof", "--no-rerun"], repo)
            self.assertEqual(pf.returncode, 0, pf.stdout + pf.stderr)
            self.assertIn("LITE_PASS", pf.stdout)

    def test_benchmark_detects_improvement_and_blocks_regression(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "old").mkdir()
            (work / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            self.assertEqual(run_dre(["init", "--name", "b", "--old-core", "old", "--new-core", "new"], work).returncode, 0)
            (work / "bench_stub.py").write_text(
                "import argparse, json\n"
                "ap=argparse.ArgumentParser(); ap.add_argument('--impl'); a=ap.parse_args()\n"
                "print(json.dumps({'p50_ms': 100.0 if a.impl == 'old' else 50.0}))\n",
                encoding="utf-8",
            )
            plan = {
                "command": [sys.executable, "bench_stub.py", "--impl", "{variant}"],
                "variants": {"old": "old", "new": "new"},
                "samples": 5, "warmups": 1, "timeout": 30, "seed": 7, "resamples": 300,
                "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1,
                "metrics": {"p50_ms": {"direction": "lower", "primary": True}},
            }
            (work / ".dre" / "benchmark.json").write_text(json.dumps(plan), encoding="utf-8")
            self.assertEqual(run_dre(["bench"], work).returncode, 0)
            res = json.loads((work / ".dre" / "benchmark-result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["metrics"]["p50_ms"]["classification"], "faster")

            (work / "bench_stub.py").write_text(
                "import argparse, json\n"
                "ap=argparse.ArgumentParser(); ap.add_argument('--impl'); a=ap.parse_args()\n"
                "print(json.dumps({'p50_ms': 100.0 if a.impl == 'old' else 125.0}))\n",
                encoding="utf-8",
            )
            self.assertEqual(run_dre(["bench"], work).returncode, 1)
            res = json.loads((work / ".dre" / "benchmark-result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["metrics"]["p50_ms"]["classification"], "worse")

    def test_verify_enforces_rerun_log_and_detects_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            shutil.copytree(self._demo_fixture, work)

            # Strict tier without --rerun-log must be rejected.
            self.assertEqual(run_dre([
                "verify", "--by", "demo-verifier", "--method", "claimed rerun", "--confirm-independent",
            ], work).returncode, 1)

            # Tampering with verifier-rerun.log must fail check-proof.
            tamper = Path(td) / "tamper"
            shutil.copytree(work, tamper)
            rlog = tamper / ".dre" / "verifier-rerun.log"
            rlog.write_text(rlog.read_text(encoding="utf-8") + "x", encoding="utf-8")
            bad = run_dre(["check-proof"], tamper)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("rerun_log", bad.stdout)

    def test_tier_aware_proof_rerun_log_content_and_doctor_next(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            # doctor/next work cleanly even before init.
            d0 = run_dre(["doctor", "--json"], work)
            n0 = run_dre(["next", "--json"], work)
            self.assertEqual(d0.returncode, 0, d0.stderr)
            self.assertEqual(n0.returncode, 0, n0.stderr)
            self.assertIn("quickstart", json.loads(n0.stdout)["command"])

            (work / "old").mkdir()
            (work / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (work / "new").mkdir()
            (work / "new" / "a.py").write_text("X = 1\n", encoding="utf-8")
            (work / "ok.py").write_text("print('ok')\n", encoding="utf-8")
            (work / "nc.py").write_text("import json\nprint(json.dumps({'mutation_detected': True, 'baseline_exit_code': 0, 'mutated_exit_code': 1, 'oracle_command': ['ok.py']}))\n", encoding="utf-8")
            self.assertEqual(run_dre([
                "init", "--name", "lite-t", "--tier", "lite",
                "--old-core", "old", "--new-core", "new",
                "--operator", "op", "--builder", "b", "--verifier", "v",
            ], work).returncode, 0)
            self.assertEqual(run_dre(["archive"], work).returncode, 0)
            (work / ".dre" / "commands.json").write_text(json.dumps({
                "baseline_old": {"cmd": [sys.executable, "ok.py"]},
                "baseline_new": {"cmd": [sys.executable, "ok.py"]},
                "differential": {"cmd": [sys.executable, "ok.py"]},
                "negative_control": {"cmd": [sys.executable, "nc.py"]},
            }), encoding="utf-8")
            for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
                self.assertEqual(run_dre(["run", nm], work).returncode, 0)
            (work / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")

            # Lite tier passes without benchmark or extension!
            pf = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(pf.returncode, 0, pf.stdout + pf.stderr)
            self.assertIn("LITE_PASS", pf.stdout)

            # Prose-only fake rerun log must be rejected even on lite tier when passed.
            fake_log = work / ".dre" / "fake.log"
            fake_log.write_text("everything looked totally fine to me\n", encoding="utf-8")
            rv_bad = run_dre(["verify", "--by", "v", "--method", "spot", "--rerun-log", str(fake_log), "--confirm-independent"], work)
            self.assertEqual(rv_bad.returncode, 1)
            self.assertIn("content verification", rv_bad.stdout)

            # Real rerun transcript passes verification and check-proof.
            real_log = work / ".dre" / "real.log"
            real_log.write_text(
                "$ oracle --impl old\nexit=0\nPASS\n"
                "$ oracle --impl new\nexit=0\nPASS\n"
                "$ differential\nexit=0\nPASS\n"
                "$ negative_control\nexit=0\nPASS\n"
                "$ dre.py firewall\nexit=0\nFIREWALL PASS\n",
                encoding="utf-8",
            )
            rv_ok = run_dre(["verify", "--by", "v", "--method", "rerun", "--rerun-log", str(real_log), "--confirm-independent"], work)
            self.assertEqual(rv_ok.returncode, 0, rv_ok.stdout + rv_ok.stderr)
            self.assertEqual(run_dre(["check-proof"], work).returncode, 0)

            # doctor after sign-off recommends check-proof.
            n1 = run_dre(["next", "--json"], work)
            self.assertEqual(json.loads(n1.stdout)["command"], "dre.py check-proof")

    def test_validate_rerun_log_rejects_adversarial_logs(self):
        sys.path.insert(0, str(ROOT / "skills" / "dre" / "scripts"))
        from dre_cli.verify import validate_rerun_log  # noqa: E402

        strict_cfg = {"mode": "partial", "tier": "strict"}
        valid_log = (
            "$ python3 oracle.py --impl old\nexit=0\nPASS\n"
            "$ python3 oracle.py --impl new\nexit=0\nPASS\n"
            "$ python3 differential.py\nexit=0\nPASS\n"
            "$ python3 negative_control.py\nexit=0\n{\"mutation_detected\": true, \"baseline_exit_code\": 0, \"mutated_exit_code\": 1}\n"
            "$ python3 dre.py firewall\nexit=0\nFIREWALL PASS\n"
            "$ python3 dre.py blast-radius\nexit=0\nBLAST-RADIUS PASS\n"
            "$ python3 bench.py --impl new\nexit=0\n{\"p50_ms\": 1.0}\n"
            "$ python3 metrics.py --impl new\nexit=0\n{\"core_loc\": 10}\n"
        )
        ok, errs, found = validate_rerun_log(valid_log, strict_cfg)
        self.assertTrue(ok, f"expected valid log to pass: {errs}")
        self.assertEqual(len(found), 8)

        adversarial_cases = {
            "keywords_only_single_exit0": (
                "oracle_old baseline_old baseline_new differential negative_control firewall blast_radius bench metrics\nexit=0\nPASS\n"
            ),
            "stuffed_single_block_echo": (
                "$ echo baseline_old baseline_new differential negative_control firewall blast_radius bench metrics\nexit=0\nPASS\n"
            ),
            "one_check_missing_exit": valid_log.replace(
                "$ python3 differential.py\nexit=0\nPASS\n",
                "$ python3 differential.py\nPASS\n",
            ),
            "one_check_failed_exit1": valid_log.replace(
                "$ python3 differential.py\nexit=0\nPASS\n",
                "$ python3 differential.py\nexit=1\nFAIL\n",
            ),
            "firewall_exit0_but_fail_body": valid_log.replace(
                "FIREWALL PASS",
                "FIREWALL FAIL: forbidden import",
            ),
            "neg_ctrl_mutation_detected_false": valid_log.replace(
                '"mutation_detected": true',
                '"mutation_detected": false',
            ),
            "single_block_combines_two_checks": (
                "$ python3 oracle.py --impl old && python3 oracle.py --impl new\nexit=0\nPASS\n"
                "$ python3 differential.py\nexit=0\nPASS\n"
                "$ python3 negative_control.py\nexit=0\nPASS\n"
                "$ python3 dre.py firewall\nexit=0\nFIREWALL PASS\n"
                "$ python3 dre.py blast-radius\nexit=0\nBLAST-RADIUS PASS\n"
                "$ python3 bench.py --impl new\nexit=0\n{}\n"
                "$ python3 metrics.py --impl new\nexit=0\n{}\n"
            ),
            "extra_failing_audit_block": valid_log + "$ python3 dre.py audit-commands --strict\nexit=1\n",
        }
        for label, bad_log in adversarial_cases.items():
            ok_bad, errs_bad, _ = validate_rerun_log(bad_log, strict_cfg)
            self.assertFalse(ok_bad, f"adversarial rerun log accepted ({label}):\n{bad_log}")
            self.assertTrue(errs_bad, f"expected errors for {label}")

    def test_documented_go_rust_java_forbidden_pattern_recipes(self):
        sys.path.insert(0, str(ROOT / "skills" / "dre" / "scripts"))
        from dre_cli.firewall import check_firewall  # noqa: E402

        cases = [
            (
                "go",
                "main.go",
                r're:^\s*(?:import\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?|\s*(?:[A-Za-z_][A-Za-z0-9_]*\s+)?)"[^"]*legacy[^"]*"',
                'package core\nimport old "example.com/app/legacy/calc"\n',
                'package core\nimport "example.com/app/billing"\n',
            ),
            (
                "rust",
                "lib.rs",
                r"re:^\s*(?:pub\s+)?(?:use|extern\s+crate)\s+(?:crate::)?legacy\b|\blegacy::",
                "use crate::legacy::pricing::total;\n",
                "pub fn total(x: i64) -> i64 { x }\n",
            ),
            (
                "java",
                "Billing.java",
                r"re:^\s*import\s+(?:static\s+)?(?:[a-z0-9_]+\.)*legacy(?:\.|;)|\b(?:[a-z0-9_]+\.)*legacy\.[A-Z]",
                "import com.acme.legacy.Pricing;\npublic class Billing {}\n",
                "package com.acme.billing;\npublic class Billing {}\n",
            ),
        ]
        with tempfile.TemporaryDirectory(prefix="dre-lang-fw-") as td:
            for lang, fname, pat, bad_src, clean_src in cases:
                work = Path(td) / lang
                (work / "old").mkdir(parents=True)
                (work / "new").mkdir(parents=True)
                (work / "old" / fname).write_text("// old\n", encoding="utf-8")
                cfg = {
                    "core": {
                        "old_paths": ["old"],
                        "new_paths": ["new"],
                        "forbidden_modules": [],
                        "forbidden_patterns": [pat],
                    }
                }
                (work / "new" / fname).write_text(bad_src, encoding="utf-8")
                ok_bad, errs_bad = check_firewall(work, cfg)
                self.assertFalse(ok_bad, f"{lang} recipe missed forbidden import:\n{bad_src}")
                self.assertTrue(errs_bad)

                (work / "new" / fname).write_text(clean_src, encoding="utf-8")
                ok_clean, errs_clean = check_firewall(work, cfg)
                self.assertTrue(ok_clean, f"{lang} recipe false-positived clean file: {errs_clean}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

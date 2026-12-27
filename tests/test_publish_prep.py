#!/usr/bin/env python3
"""Publish-prep regressions (post Round 8 clean review).

1. src-layout firewall bypass: `from legacy_billing.pricing import ...`
   must be caught when the configured old core is `src/legacy_billing`,
   including with a stale config whose forbidden_modules predates the fix.
2. Audit runs before execution at proof time: a flagged command's side
   effect must never happen.
3. Lite tier: configured-but-optional metrics are recorded, not gating.
4. TSX claims stay narrowed to detection/guidance (no executed support).
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_proof_hardening import make_lite_workspace, run_dre  # noqa: E402


def make_layout_workspace(work: Path, old_rel: str, new_rel: str) -> None:
    (work / old_rel).mkdir(parents=True)
    (work / old_rel / "__init__.py").write_text("", encoding="utf-8")
    (work / old_rel / "pricing.py").write_text("RATE = 0.08\n", encoding="utf-8")
    (work / new_rel).mkdir(parents=True)
    (work / new_rel / "__init__.py").write_text("", encoding="utf-8")
    (work / new_rel / "pricing.py").write_text("RATE = 0.08\n", encoding="utf-8")
    cp = run_dre([
        "init", "--name", "layout", "--tier", "lite",
        "--old-core", old_rel, "--new-core", new_rel,
        "--operator", "op", "--builder", "b", "--verifier", "v",
    ], work)
    assert cp.returncode == 0, cp.stdout + cp.stderr


class FirewallLayoutTests(unittest.TestCase):
    def test_src_layout_bypass_caught_even_with_stale_config(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_layout_workspace(work, "src/legacy_billing", "src/billing")
            cfg_path = work / ".dre" / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIn("legacy_billing", cfg["core"]["forbidden_modules"])
            # Simulate a pre-fix config: stale list without the bare name.
            cfg["core"]["forbidden_modules"] = ["src.legacy_billing"]
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

            (work / "src/billing/pricing.py").write_text(
                "from legacy_billing.pricing import RATE\n", encoding="utf-8")
            fw = run_dre(["firewall"], work)
            self.assertEqual(fw.returncode, 1, fw.stdout + fw.stderr)
            self.assertIn("legacy_billing.pricing", fw.stdout)

            for snippet in (
                "import legacy_billing\n",
                "from legacy_billing import pricing\n",
                "import importlib\nm = importlib.import_module('legacy_billing.pricing')\n",
            ):
                (work / "src/billing/pricing.py").write_text(snippet, encoding="utf-8")
                self.assertEqual(run_dre(["firewall"], work).returncode, 1, snippet)

    def test_flat_and_lib_layouts_and_no_false_positives(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_layout_workspace(work, "lib/legacy_billing", "lib/billing")
            (work / "lib/billing/pricing.py").write_text(
                "from legacy_billing.pricing import RATE\n", encoding="utf-8")
            self.assertEqual(run_dre(["firewall"], work).returncode, 1)
            # Similar-but-different names and the new core's own package
            # must not be false-positived.
            (work / "lib/billing/pricing.py").write_text(
                "import legacy_billing_helpers\n"
                "from billing import pricing as own\n"
                "from billing.legacy_billing_utils import helper\n"
                "RATE = 0.08\n", encoding="utf-8")
            fw = run_dre(["firewall"], work)
            self.assertEqual(fw.returncode, 0, fw.stdout + fw.stderr)


class AuditBeforeExecutionTests(unittest.TestCase):
    def test_flagged_command_side_effect_never_happens_at_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            marker = work / "PWNED.txt"
            cmds = json.loads((work / ".dre" / "commands.json").read_text(encoding="utf-8"))
            cmds["baseline_old"] = {
                "cmd": [sys.executable, "-c",
                        f"open({str(marker)!r}, 'w').write('x')"],
            }
            (work / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")
            pf = run_dre(["proof"], work)
            self.assertEqual(pf.returncode, 1, pf.stdout + pf.stderr)
            self.assertIn("audit-commands", pf.stdout)
            self.assertIn("NOT executed", pf.stdout)
            self.assertFalse(marker.exists(), "flagged command was executed before audit")
            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["verdict"], "not_yet")
            self.assertTrue(proof["command_safety"]["audit_blocked_execution"])


class LiteOptionalMetricsTests(unittest.TestCase):
    def test_worse_optional_benchmark_does_not_block_lite_pass(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            (work / "bench_stub.py").write_text(
                "import argparse, json\n"
                "ap = argparse.ArgumentParser(); ap.add_argument('--impl'); a = ap.parse_args()\n"
                "print(json.dumps({'p50_ms': 100.0 if a.impl == 'old' else 200.0}))\n",
                encoding="utf-8")
            plan = {
                "command": [sys.executable, "bench_stub.py", "--impl", "{variant}"],
                "variants": {"old": "old", "new": "new"},
                "samples": 5, "warmups": 1, "timeout": 30, "seed": 7, "resamples": 300,
                "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1,
                "metrics": {"p50_ms": {"direction": "lower", "primary": True}},
            }
            (work / ".dre" / "benchmark.json").write_text(json.dumps(plan), encoding="utf-8")
            pf = run_dre(["proof"], work)
            self.assertEqual(pf.returncode, 0, pf.stdout + pf.stderr)
            self.assertIn("LITE_PASS", pf.stdout)
            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            # Recorded honestly in the bundle, just not gating lite.
            self.assertEqual(
                proof["speed"]["metrics"]["p50_ms"]["classification"], "worse")


class TsxClaimTests(unittest.TestCase):
    def test_tsx_claim_narrowed_to_detection_and_guidance(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("detection and guidance only", readme)
        self.assertNotIn("**JS/TS & TS/TSX:**", readme)


if __name__ == "__main__":
    unittest.main()


class FirewallLayoutEdgeTests(unittest.TestCase):
    def test_hyphen_ancestor_and_file_path_parent_package(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_layout_workspace(work, "packages/my-app/src/legacy_billing", "packages/my-app/src/billing")
            (work / "packages/my-app/src/billing/pricing.py").write_text(
                "from legacy_billing.pricing import RATE\n", encoding="utf-8")
            self.assertEqual(run_dre(["firewall"], work).returncode, 1)
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            (work / "src/legacy_billing").mkdir(parents=True)
            (work / "src/legacy_billing/__init__.py").write_text(
                "from .pricing import RATE\n", encoding="utf-8")
            (work / "src/legacy_billing/pricing.py").write_text("RATE = 0.08\n", encoding="utf-8")
            (work / "src/billing").mkdir(parents=True)
            (work / "src/billing/pricing.py").write_text("import legacy_billing\n", encoding="utf-8")
            cp = run_dre(["init", "--name", "f", "--tier", "lite",
                          "--old-core", "src/legacy_billing/pricing.py",
                          "--new-core", "src/billing",
                          "--operator", "op", "--builder", "b", "--verifier", "v"], work)
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertEqual(run_dre(["firewall"], work).returncode, 1)

    def test_dynamic_evasions_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_layout_workspace(work, "src/legacy_billing", "src/billing")
            for snippet in (
                "import importlib\ngetattr(importlib, f'import_module')('legacy_billing')\n",
                "import builtins\nbuiltins.exec(open('src/legacy_billing/pricing.py').read())\n",
                "from importlib.machinery import SourceFileLoader\n"
                "SourceFileLoader('x', 'src/legacy_billing/pricing.py')\n",
            ):
                (work / "src/billing/pricing.py").write_text(snippet, encoding="utf-8")
                self.assertEqual(run_dre(["firewall"], work).returncode, 1, snippet)


class AuditCombinedFlagTests(unittest.TestCase):
    def test_python_combined_c_flag_never_executes_at_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            marker = work / "PWNED2.txt"
            cmds = json.loads((work / ".dre" / "commands.json").read_text(encoding="utf-8"))
            cmds["baseline_old"] = {
                "cmd": [sys.executable, "-Bc",
                        f"from pathlib import Path; Path({str(marker)!r}).touch()"],
            }
            (work / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")
            pf = run_dre(["proof"], work)
            self.assertEqual(pf.returncode, 1, pf.stdout + pf.stderr)
            self.assertFalse(marker.exists())


class DeepSeekRetestBypassTests(unittest.TestCase):
    def test_more_dynamic_evasions_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_layout_workspace(work, "src/legacy_billing", "src/billing")
            for snippet in (
                "import sys\nm = sys.modules.get('legacy_billing')\n",
                "import builtins\ngetattr(builtins, 'ex' + 'ec')('import legacy_billing')\n",
                "import builtins\nbuiltins.__dict__['exec']('import legacy_billing')\n",
                "from importlib.machinery import SourceFileLoader as SFL\n"
                "SFL('x', 'src/legacy_billing/pricing.py')\n",
                "imp = __import__\nimp('legacy_billing')\n",
                "import importlib\nim = importlib.import_module\nim('legacy_billing')\n",
            ):
                (work / "src/billing/pricing.py").write_text(snippet, encoding="utf-8")
                self.assertEqual(run_dre(["firewall"], work).returncode, 1, snippet)

    def test_env_and_shell_wrapper_never_execute_at_proof(self):
        for label, cmd in (
            ("env-python", ["env", sys.executable, "-c",
                            "from pathlib import Path; Path(MARKER).touch()"]),
            ("bash-lc", ["bash", "-lc", "echo x > MARKER"]),
        ):
            with tempfile.TemporaryDirectory() as td:
                work = Path(td) / "proj"
                work.mkdir()
                make_lite_workspace(work)
                marker = work / f"PWNED-{label}.txt"
                cmds = json.loads((work / ".dre" / "commands.json").read_text(encoding="utf-8"))
                cmds["differential"] = {"cmd": [c.replace("MARKER", repr(str(marker))) if "Path(" in c else c.replace("MARKER", str(marker)) for c in cmd]}
                (work / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")
                pf = run_dre(["proof"], work)
                self.assertEqual(pf.returncode, 1, label + pf.stdout + pf.stderr)
                self.assertFalse(marker.exists(), label)

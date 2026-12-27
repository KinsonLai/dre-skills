#!/usr/bin/env python3
"""Tests for the flagship dre.py self-rescue case study (committed before/ snapshot + differential proof)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CS_DIR = ROOT / "case-studies" / "dre-cli-rescue"


class CliRescueCaseStudyTests(unittest.TestCase):
    def test_dre_cli_self_rescue_reproduces_and_improves_complexity(self):
        self.assertTrue((CS_DIR / "before" / "dre.py").is_file(), "missing committed before/dre.py snapshot")
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "rescue"
            cmd = [sys.executable, str(CS_DIR / "run_case_study.py"), "--workdir", str(work)]
            if os.environ.get("DRE_FULL_TESTS") != "1":
                cmd.append("--fast")
            cp = subprocess.run(
                cmd,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=240,
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("STANDARD_PASS", cp.stdout)
            self.assertIn("unexplained=0", cp.stdout)

            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["verdict"], "standard_pass")
            self.assertTrue(proof["behavior"]["differential"])
            self.assertTrue(proof["behavior"]["negative_control"]["mutation_detected"])
            self.assertTrue(proof["cleanliness"]["passed"])

            verifier = json.loads((work / ".dre" / "verifier.json").read_text(encoding="utf-8"))
            self.assertTrue(verifier["signed"])
            self.assertIsNotNone(verifier["rerun_log"]["checks_found"])

            # Verify committed summary matches real improvements.
            summary = json.loads((CS_DIR / "artifacts" / "proof-summary.json").read_text(encoding="utf-8"))
            bm = summary["raw_metrics_before"]
            am = summary["raw_metrics_after"]
            self.assertLess(am["max_file_lines"], bm["max_file_lines"])
            self.assertLess(am["max_function_lines"], bm["max_function_lines"])
            self.assertLess(am["max_nesting"], bm["max_nesting"])
            self.assertLess(am["max_function_branches"], bm["max_function_branches"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

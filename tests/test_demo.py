#!/usr/bin/env python3
"""End-to-end verification of the runnable DRE pricing-core demo."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_RUNNER = ROOT / "demo" / "run_demo.py"


class DemoTests(unittest.TestCase):
    def test_full_demo_passes_and_enforces_proof_gates(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "demo"
            cmd = [sys.executable, str(DEMO_RUNNER), "--workdir", str(work)]
            if os.environ.get("DRE_FULL_TESTS") != "1":
                cmd.append("--fast")
            cp = subprocess.run(
                cmd,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=180,
            )
            self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
            self.assertIn("Proof verdict:   strictly_better", cp.stdout)
            self.assertIn("free-text note rejected", cp.stdout)
            self.assertIn("importlib alias bypass caught", cp.stdout)
            self.assertIn("Tamper test:     1-byte edit to differential log -> check-proof FAIL", cp.stdout)

            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["verdict"], "strictly_better")
            self.assertTrue(proof["behavior"]["differential"])
            self.assertTrue(proof["behavior"]["firewall_clean"])
            nc = proof["behavior"]["negative_control"]
            self.assertIsInstance(nc, dict)
            self.assertTrue(nc["mutation_detected"])
            self.assertEqual(nc["baseline_exit_code"], 0)
            self.assertNotEqual(nc["mutated_exit_code"], 0)
            self.assertIn("vip_free_shipping", nc["failing_cases"])

            self.assertTrue(proof["cleanliness"]["passed"])
            self.assertTrue(proof["extensibility"]["passed"])
            self.assertEqual(proof["extensibility"]["drills"][0]["old"]["files_touched"], 2)
            self.assertEqual(proof["extensibility"]["drills"][0]["new"]["files_touched"], 1)
            self.assertEqual(proof["command_safety"]["shell_used_commands"], [])

            verifier = json.loads((work / ".dre" / "verifier.json").read_text(encoding="utf-8"))
            self.assertTrue(verifier["signed"])
            self.assertEqual(verifier["by"], "demo-verifier")
            self.assertEqual(verifier["bundle_sha256"], proof["bundle_sha256"])
            self.assertIsNotNone(verifier["rerun_log"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

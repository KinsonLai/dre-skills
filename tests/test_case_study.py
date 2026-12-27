#!/usr/bin/env python3
"""End-to-end verification of the honest booking-ledger rescue case study."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CS_DIR = ROOT / "case-studies" / "booking-ledger-rescue"
CS_RUNNER = CS_DIR / "run_case_study.py"


class CaseStudyTests(unittest.TestCase):
    def test_booking_case_study_reproduces_honest_not_yet_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "cs"
            cmd = [sys.executable, str(CS_RUNNER), "--workdir", str(work)]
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
            self.assertIn("NOT_YET (exit 1, verify refused to sign)", cp.stdout)
            self.assertIn("unexplained=0", cp.stdout)
            self.assertIn("6 reproduced in legacy & fixed in core", cp.stdout)

            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["verdict"], "not_yet")
            self.assertTrue(proof["behavior"]["differential"])
            self.assertTrue(proof["behavior"]["negative_control"]["mutation_detected"])
            self.assertFalse(proof["cleanliness"]["passed"])
            self.assertFalse(proof["speed"]["passed"])
            self.assertTrue(proof["extensibility"]["passed"])
            self.assertFalse((work / ".dre" / "verifier.json").exists())

            # Committed artifacts stay present and internally consistent.
            summary = json.loads((CS_DIR / "artifacts" / "proof-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["verdict"], "not_yet")


if __name__ == "__main__":
    unittest.main(verbosity=2)

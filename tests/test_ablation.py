#!/usr/bin/env python3
"""Tests for the reproducible deterministic multi-fixture, multi-seed naive-vs-DRE ablation."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AB_DIR = ROOT / "case-studies" / "naive-vs-dre-ablation"


class AblationTests(unittest.TestCase):
    def test_naive_vs_dre_ablation_reproduces_exact_counts(self):
        cp = subprocess.run(
            [sys.executable, str(AB_DIR / "run_ablation.py")],
            cwd=str(ROOT),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("3 domains x 3 seeds ([101, 202, 303]) | 20 hidden rules", cp.stdout)
        self.assertIn("naive=20/20 silent regressions (212/262 grid, 345/450 seeded)", cp.stdout)
        self.assertIn("dre=0/20 (0/262 grid, 0/450 seeded)", cp.stdout)
        self.assertIn("legacy=4/4 | naive=4/4 | dre=4/4", cp.stdout)
        self.assertIn("firewall=PASS | neg-ctrl=0->1", cp.stdout)

        report = json.loads((AB_DIR / "artifacts" / "ablation-report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["kind"], "deterministic-controlled-fixture-ablation")
        self.assertEqual(report["fixtures_total"], 3)
        self.assertEqual(report["seeds"], [101, 202, 303])
        agg = report["aggregate"]
        self.assertEqual(agg["hidden_rules_total"], 20)
        self.assertEqual(agg["happy_path_total"], 12)
        self.assertEqual(agg["naive_silent_regressions"], 20)
        self.assertEqual(agg["dre_silent_regressions"], 0)
        self.assertEqual(agg["naive_structured_mismatches"], 212)
        self.assertEqual(agg["dre_structured_mismatches"], 0)
        self.assertEqual(agg["naive_seeded_mismatches_total"], 345)
        self.assertEqual(agg["dre_seeded_mismatches_total"], 0)
        self.assertTrue(agg["all_firewalls_clean"])
        self.assertTrue(agg["all_negative_controls_detected"])
        self.assertGreater(agg["loc_totals"]["dre"], agg["loc_totals"]["naive"])
        self.assertEqual({f["name"] for f in report["fixtures"]}, {"billing", "shipping", "inventory"})
        for fx in report["fixtures"]:
            self.assertEqual(fx["dre_rewrite"]["silent_regressions_shipped"], 0)
            self.assertTrue(fx["dre_rewrite"]["firewall_clean"])
            self.assertTrue(fx["dre_rewrite"]["negative_control"]["mutation_detected"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

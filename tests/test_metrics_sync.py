#!/usr/bin/env python3
"""Ensure all cited metrics in docs, case studies, EVIDENCE, PUBLISH_CHECKLIST, and SVGs match committed artifacts."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / "scripts" / "sync_metrics.py"


class MetricsSyncTests(unittest.TestCase):
    def test_all_docs_and_svgs_match_committed_artifacts(self):
        cp = subprocess.run(
            [sys.executable, str(SYNC), "--check"],
            cwd=str(ROOT),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("METRICS-SYNC PASS", cp.stdout)

    def test_metric_drift_fails_across_every_doc_surface(self):
        with tempfile.TemporaryDirectory(prefix="dre-drift-") as td:
            base = Path(td) / "repo"
            for rel in (
                "README.md",
                "PUBLISH_CHECKLIST.md",
                "docs/index.html", "docs/tutorial.md", "docs/concepts.md", "docs/cli.md", "docs/skills.md", "docs/faq.md", "docs/evidence.md",
                "docs/assets",
                "assets",
                "examples/EVIDENCE.md",
                "examples/01-lite-module-rescue.md",
                "case-studies/dre-cli-rescue/README.md",
                "case-studies/dre-cli-rescue/artifacts",
                "case-studies/dre-cli-rescue/metrics.py",
                "case-studies/dre-cli-rescue/before",
                "skills",
                "case-studies/booking-ledger-rescue/README.md",
                "case-studies/booking-ledger-rescue/artifacts",
                "case-studies/naive-vs-dre-ablation/README.md",
                "case-studies/naive-vs-dre-ablation/artifacts",
                "demo/artifacts",
            ):
                src = ROOT / rel
                dst = base / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    shutil.copy2(src, dst)

            import json as _json
            _struct = _json.loads((ROOT / "case-studies/dre-cli-rescue/artifacts/structure-report.json").read_text(encoding="utf-8"))
            _max_new = _struct["raw_after"]["max_file_lines"]
            _loc_pct = f"{(_struct['raw_after']['core_loc'] - _struct['raw_before']['core_loc']) / _struct['raw_before']['core_loc'] * 100:+.1f}%"
            mutations = [
                ("README.md", f"`2326→{_max_new}`", "`2326→522`"),
                ("docs/index.html", "R=3.107", "R=3.08x"),
                ("examples/EVIDENCE.md", "0.1834 -> 0.5698 ms", "0.1824 -> 0.5783 ms"),
                ("PUBLISH_CHECKLIST.md", "**four** runnable suites", "**three** runnable suites"),
                ("case-studies/dre-cli-rescue/README.md", f"`{_loc_pct}`", "`+30.5%`"),
                ("case-studies/booking-ledger-rescue/README.md", "`+145.7%`", "`+120.0%`"),
                ("case-studies/naive-vs-dre-ablation/README.md", "`20 / 20`", "`8 / 8`"),
                ("docs/evidence.md", "`2326→701`", "`2326→522`"),
                ("assets/demo-terminal.svg", "1.5058", "1.5032"),
                ("assets/demo-terminal-animated.svg", "R=3.107", "R=3.08x"),
            ]
            for rel, old, new in mutations:
                target = base / rel
                orig = target.read_text(encoding="utf-8")
                self.assertIn(old, orig, f"mutation anchor {old!r} missing in {rel}")
                target.write_text(orig.replace(old, new, 1), encoding="utf-8")
                cp = subprocess.run(
                    [sys.executable, str(SYNC), "--root", str(base), "--check"],
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(cp.returncode, 1, f"drift check missed edit in {rel}: {old} -> {new}")
                self.assertIn("METRICS-SYNC FAIL", cp.stdout)
                target.write_text(orig, encoding="utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Round 8: narrowed positioning + leftover edges.

1. quickstart on a dir literally named `legacy` must not false-positive
   the firewall on innocent docstrings mentioning the word.
2. quickstart on the repo root refuses instead of writing .dre/ outside.
3. audit-commands findings are a proof gate, not just a recorded count.
4. `dre.py card` renders a shareable Markdown proof card from proof.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_proof_hardening import make_lite_workspace, run_dre  # noqa: E402


class Round8Tests(unittest.TestCase):
    def test_quickstart_legacy_name_no_firewall_false_positive(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            (repo / "legacy").mkdir(parents=True)
            (repo / "legacy" / "billing.py").write_text("RATE = 0.08  # WORKAROUND: VIP rate\n", encoding="utf-8")
            (repo / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
            qs = run_dre(["quickstart", "legacy"], repo)
            self.assertEqual(qs.returncode, 0, qs.stdout + qs.stderr)
            cfg = json.loads((repo / ".dre" / "config.json").read_text(encoding="utf-8"))
            self.assertNotIn("legacy", cfg["core"]["forbidden_patterns"])
            new_dir = repo / cfg["core"]["new_paths"][0]
            new_dir.mkdir(parents=True, exist_ok=True)
            (new_dir / "billing.py").write_text(
                '"""Replaces the legacy billing rules cleanly."""\nRATE = 0.08\n', encoding="utf-8")
            fw = run_dre(["firewall"], repo)
            self.assertEqual(fw.returncode, 0, fw.stdout + fw.stderr)
            # A real import of the old core still fails.
            (new_dir / "billing.py").write_text("import legacy.billing\nRATE = legacy.billing.RATE\n", encoding="utf-8")
            self.assertEqual(run_dre(["firewall"], repo).returncode, 1)

    def test_quickstart_repo_root_refuses_without_writing_outside(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            (repo / "src").mkdir(parents=True)
            (repo / "src" / "a.py").write_text("X = 1\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            qs = run_dre(["quickstart", "."], repo)
            self.assertEqual(qs.returncode, 2, qs.stdout + qs.stderr)
            self.assertIn("repo root", qs.stdout + qs.stderr)
            self.assertFalse((Path(td) / ".dre").exists())
            self.assertFalse((repo / ".dre").exists())

    def test_audit_findings_block_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            cmds = json.loads((work / ".dre" / "commands.json").read_text(encoding="utf-8"))
            cmds["baseline_old"] = {"cmd": [sys.executable, "-c", "print('inline')"]}
            (work / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")
            pf = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(pf.returncode, 1, pf.stdout + pf.stderr)
            self.assertIn("audit-commands", pf.stdout)
            proof = json.loads((work / ".dre" / "proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["verdict"], "not_yet")

    def test_card_renders_shareable_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            self.assertEqual(run_dre(["proof", "--no-rerun"], work).returncode, 0)
            card = run_dre(["card"], work)
            self.assertEqual(card.returncode, 0, card.stdout + card.stderr)
            self.assertIn("DRE proof card", card.stdout)
            self.assertIn("LITE_PASS", card.stdout)
            self.assertIn("attested, not proven", card.stdout)
            out = Path(td) / "card.md"
            self.assertEqual(run_dre(["card", "--out", str(out)], work).returncode, 0)
            self.assertIn("Blockers: none", out.read_text(encoding="utf-8"))

    def test_card_without_proof_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            self.assertEqual(run_dre(["card"], work).returncode, 2)


if __name__ == "__main__":
    unittest.main()

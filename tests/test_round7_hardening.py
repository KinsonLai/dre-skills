#!/usr/bin/env python3
"""Regression tests for the Round 7 clean-review P0/P1 attacks.

1. Flagship metrics must match live code (sync_metrics fails on drift).
2. No dead packet.py: the module is the real pack-verifier path.
3. Post-proof .dre/config.json tampering (verifier/tier swap) must fail.
4. Partial blast-radius without .git/snapshot fails closed (proof + pack).
5. Firewall fails closed on non-UTF-8 core files instead of skipping.
6. Core paths under skip dirs (build/, node_modules/) are hash-bound+packed.
7. pack-verifier --force cannot delete ancestors or arbitrary directories.
"""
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
sys.path.insert(0, str(ROOT / "tests"))
from test_proof_hardening import RERUN_LOG, make_lite_workspace, run_dre, sign  # noqa: E402


def edit_config(work: Path, mutate) -> dict:
    cfg_path = work / ".dre" / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    mutate(cfg)
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    return cfg


class Round7HardeningTests(unittest.TestCase):
    def test_live_metrics_drift_fails_sync_check(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "repo"
            for rel in (
                "README.md", "PUBLISH_CHECKLIST.md", "docs/index.html", "docs/tutorial.md", "docs/concepts.md", "docs/cli.md", "docs/skills.md", "docs/faq.md", "docs/evidence.md", "docs/assets",
                "assets", "examples/EVIDENCE.md", "examples/01-lite-module-rescue.md",
                "case-studies/dre-cli-rescue/README.md", "case-studies/dre-cli-rescue/artifacts",
                "case-studies/dre-cli-rescue/metrics.py", "case-studies/dre-cli-rescue/before",
                "case-studies/booking-ledger-rescue/README.md",
                "case-studies/booking-ledger-rescue/artifacts",
                "case-studies/naive-vs-dre-ablation/README.md",
                "case-studies/naive-vs-dre-ablation/artifacts",
                "demo/artifacts", "skills",
            ):
                src, dst = ROOT / rel, base / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__")) if src.is_dir() else shutil.copy2(src, dst)
            sync = ROOT / "scripts" / "sync_metrics.py"
            ok = subprocess.run([sys.executable, str(sync), "--root", str(base), "--check"],
                                text=True, capture_output=True, timeout=60)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            # One extra line in live code = flagship numbers no longer true.
            target = base / "skills" / "dre" / "scripts" / "dre_cli" / "verify.py"
            target.write_text(target.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
            bad = subprocess.run([sys.executable, str(sync), "--root", str(base), "--check"],
                                 text=True, capture_output=True, timeout=60)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("live metric drift", bad.stdout)

    def test_packet_module_is_real_path_not_dead_code(self):
        packet = ROOT / "skills" / "dre" / "scripts" / "dre_cli" / "packet.py"
        self.assertTrue(packet.is_file())
        verify_src = (ROOT / "skills" / "dre" / "scripts" / "dre_cli" / "verify.py").read_text(encoding="utf-8")
        self.assertIn("from .packet import", verify_src)
        self.assertIn("def cmd_pack_verifier", packet.read_text(encoding="utf-8"))

    def test_post_proof_config_tamper_fails_verify_and_check_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            self.assertEqual(run_dre(["proof", "--no-rerun"], work).returncode, 0)
            self.assertEqual(sign(work).returncode, 0)
            self.assertEqual(run_dre(["check-proof"], work).returncode, 0)
            original = (work / ".dre" / "config.json").read_text(encoding="utf-8")

            # Swap the designated verifier after sealing: attacker cannot sign,
            # and the previously signed bundle no longer checks out.
            edit_config(work, lambda c: c["owners"].__setitem__("verifier", "attacker"))
            log = Path(td) / "rerun.log"
            log.write_text(RERUN_LOG, encoding="utf-8")
            atk = run_dre(["verify", "--by", "attacker", "--method", "x",
                           "--rerun-log", str(log), "--confirm-independent"], work)
            self.assertNotEqual(atk.returncode, 0, atk.stdout + atk.stderr)
            self.assertEqual(run_dre(["check-proof"], work).returncode, 1)

            # Tier downgrade after sealing also fails.
            (work / ".dre" / "config.json").write_text(original, encoding="utf-8")
            self.assertEqual(run_dre(["check-proof"], work).returncode, 0)
            edit_config(work, lambda c: c.__setitem__("tier", "strict"))
            bad = run_dre(["check-proof"], work)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("config.json modified after proof", bad.stdout)

    def test_partial_without_git_or_snapshot_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            edit_config(work, lambda c: (c.__setitem__("mode", "partial"),
                                         c["core"].__setitem__("allowed_paths", ["new"])))
            self.assertFalse((work / ".git").exists())
            br = run_dre(["blast-radius"], work)
            self.assertNotEqual(br.returncode, 0)
            pf = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(pf.returncode, 1, pf.stdout + pf.stderr)
            self.assertIn("blast_radius", pf.stdout)
            self.assertIn("fails closed", pf.stdout)
            pk = run_dre(["pack-verifier", "--out", str(Path(td) / "packet"), "--force"], work)
            self.assertEqual(pk.returncode, 2, pk.stdout + pk.stderr)
            self.assertFalse((Path(td) / "packet").exists())

    def test_firewall_fails_closed_on_non_utf8_core_file(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            (work / "new" / "evil.py").write_bytes(b"import old\n\xff\xfe\x00binary")
            fw = run_dre(["firewall"], work)
            self.assertEqual(fw.returncode, 1, fw.stdout + fw.stderr)
            self.assertIn("fails closed", fw.stdout)
            self.assertIn("evil.py", fw.stdout)

    def test_core_under_skip_dirs_is_bound_and_packed(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            for rel in ("build/core", "node_modules/core"):
                d = work / rel
                d.mkdir(parents=True)
                (d / "a.py").write_text("X = 1\n", encoding="utf-8")
            edit_config(work, lambda c: (
                c["core"].__setitem__("new_paths", ["new", "build/core", "node_modules/core"]),
                c["core"].__setitem__("allowed_paths", ["new", "build/core", "node_modules/core"]),
            ))
            self.assertEqual(run_dre(["proof", "--no-rerun"], work).returncode, 0)
            self.assertEqual(sign(work).returncode, 0)
            self.assertEqual(run_dre(["check-proof"], work).returncode, 0)
            for rel in ("build/core/a.py", "node_modules/core/a.py"):
                target = work / rel
                target.write_text("X = 999  # post-sign edit in skip dir\n", encoding="utf-8")
                bad = run_dre(["check-proof"], work)
                self.assertEqual(bad.returncode, 1, f"edit in {rel} not caught")
                self.assertIn(rel, bad.stdout)
                target.write_text("X = 1\n", encoding="utf-8")
            packet = Path(td) / "packet"
            pk = run_dre(["pack-verifier", "--out", str(packet), "--force"], work)
            self.assertEqual(pk.returncode, 0, pk.stdout + pk.stderr)
            self.assertTrue((packet / "build" / "core" / "a.py").is_file())
            self.assertTrue((packet / "node_modules" / "core" / "a.py").is_file())

    def test_pack_force_cannot_delete_ancestor_or_arbitrary_dir(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            # Ancestor of the project root.
            anc = run_dre(["pack-verifier", "--out", str(Path(td)), "--force"], work)
            self.assertEqual(anc.returncode, 2, anc.stdout + anc.stderr)
            self.assertTrue((work / ".dre" / "config.json").is_file())
            # Arbitrary populated directory without a packet marker.
            victim = Path(td) / "victim"
            victim.mkdir()
            (victim / "keep.txt").write_text("precious\n", encoding="utf-8")
            arb = run_dre(["pack-verifier", "--out", str(victim), "--force"], work)
            self.assertEqual(arb.returncode, 2, arb.stdout + arb.stderr)
            self.assertEqual((victim / "keep.txt").read_text(encoding="utf-8"), "precious\n")
            # Re-packing over a real previous packet still works.
            packet = Path(td) / "packet"
            self.assertEqual(run_dre(["pack-verifier", "--out", str(packet), "--force"], work).returncode, 0)
            self.assertEqual(run_dre(["pack-verifier", "--out", str(packet), "--force"], work).returncode, 0)


if __name__ == "__main__":
    unittest.main()


class PostReviewFixTests(unittest.TestCase):
    def test_firewall_rejects_symlinked_core_file(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            (work / "new" / "a.py").unlink()
            (work / "new" / "a.py").symlink_to(work / "old" / "a.py")
            fw = run_dre(["firewall"], work)
            self.assertEqual(fw.returncode, 1, fw.stdout + fw.stderr)
            self.assertIn("symlink", fw.stdout)

    def test_secrets_py_source_module_is_hash_bound(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            (work / "new" / "secrets.py").write_text("TOKEN = 'safe'\n", encoding="utf-8")
            self.assertEqual(run_dre(["proof", "--no-rerun"], work).returncode, 0)
            self.assertEqual(sign(work).returncode, 0)
            (work / "new" / "secrets.py").write_text("TOKEN = 'EVIL'\n", encoding="utf-8")
            self.assertEqual(run_dre(["check-proof"], work).returncode, 1)

    def test_dre_cli_parses_under_python310_grammar(self):
        import ast
        for py in sorted((ROOT / "skills" / "dre" / "scripts").rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            ast.parse(py.read_text(encoding="utf-8"), filename=str(py), feature_version=(3, 10))

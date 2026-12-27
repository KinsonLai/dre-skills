#!/usr/bin/env python3
"""Regression tests for the three proof/packet attacks found in clean review.

1. Fabricated results/logs with no real oracle must not reach a signed PASS.
2. Editing code, oracle, or tests after signing must fail check-proof.
3. pack-verifier must not leak secrets or follow symlinks out of the repo.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRE = ROOT / "skills" / "dre" / "scripts" / "dre.py"
RERUN_LOG = (
    "$ oracle --impl old\nexit=0\nPASS\n"
    "$ oracle --impl new\nexit=0\nPASS\n"
    "$ differential\nexit=0\nPASS\n"
    "$ negative_control\nexit=0\nPASS\n"
    "$ dre.py firewall\nexit=0\nFIREWALL PASS\n"
)


def run_dre(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DRE), *args], cwd=str(cwd), shell=False,
        text=True, encoding="utf-8", errors="replace",
        capture_output=True, timeout=120,
    )


def make_lite_workspace(work: Path, *, real_oracle: bool = True) -> None:
    (work / "old").mkdir(parents=True)
    (work / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
    (work / "new").mkdir()
    (work / "new" / "a.py").write_text("X = 1\n", encoding="utf-8")
    (work / "tests").mkdir()
    (work / "tests" / "test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    if real_oracle:
        (work / "oracle.py").write_text("print('oracle ok')\n", encoding="utf-8")
        (work / "differential.py").write_text("print('diff ok')\n", encoding="utf-8")
        (work / "negative_control.py").write_text(
            "import json\nprint(json.dumps({'mutation_detected': True, "
            "'baseline_exit_code': 0, 'mutated_exit_code': 1, "
            "'oracle_command': ['oracle.py']}))\n", encoding="utf-8")
    cp = run_dre([
        "init", "--name", "hardening", "--tier", "lite",
        "--old-core", "old", "--new-core", "new",
        "--operator", "op", "--builder", "b", "--verifier", "v",
    ], work)
    assert cp.returncode == 0, cp.stderr
    assert run_dre(["archive"], work).returncode == 0
    (work / ".dre" / "commands.json").write_text(json.dumps({
        "baseline_old": {"cmd": [sys.executable, "oracle.py", "--impl", "old"]},
        "baseline_new": {"cmd": [sys.executable, "oracle.py", "--impl", "new"]},
        "differential": {"cmd": [sys.executable, "differential.py"]},
        "negative_control": {"cmd": [sys.executable, "negative_control.py"]},
    }), encoding="utf-8")
    (work / ".dre" / "conformance.json").write_text(
        json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}),
        encoding="utf-8")


def sign(work: Path) -> subprocess.CompletedProcess[str]:
    log = work.parent / "rerun.log"
    log.write_text(RERUN_LOG, encoding="utf-8")
    return run_dre([
        "verify", "--by", "v", "--method", "clean-copy rerun",
        "--rerun-log", str(log), "--confirm-independent",
    ], work)


class ProofHardeningTests(unittest.TestCase):
    def test_fabricated_logs_without_oracle_cannot_reach_signed_pass(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work, real_oracle=False)
            # Fabricate a complete, hash-consistent results.json + logs.
            evidence = work / ".dre" / "evidence"
            evidence.mkdir(parents=True, exist_ok=True)
            results = {}
            for name in ("baseline_old", "baseline_new", "differential", "negative_control"):
                body = "PASS\n"
                if name == "negative_control":
                    body = ('{"mutation_detected": true, "baseline_exit_code": 0, '
                            '"mutated_exit_code": 1, "oracle_command": ["oracle.py"]}\n')
                log = evidence / f"{name}-fake.log"
                log.write_text(f"$ fake {name}\nexit=0\n--- stdout ---\n{body}--- stderr ---\n",
                               encoding="utf-8")
                results[name] = {
                    "passed": True, "exit_code": 0, "shell_used": False,
                    "log": log.relative_to(work).as_posix(),
                    "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
                }
            (work / ".dre" / "results.json").write_text(json.dumps(results), encoding="utf-8")

            pf = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(pf.returncode, 1, pf.stdout + pf.stderr)
            self.assertIn("NOT_YET", pf.stdout)
            self.assertNotEqual(sign(work).returncode, 0)
            self.assertNotEqual(run_dre(["check-proof"], work).returncode, 0)

    def test_post_sign_edits_to_code_oracle_or_tests_fail_check_proof(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            pf = run_dre(["proof", "--no-rerun"], work)
            self.assertEqual(pf.returncode, 0, pf.stdout + pf.stderr)
            self.assertIn("LITE_PASS", pf.stdout)
            # Signing without a rerun transcript is refused on lite too.
            no_log = run_dre(["verify", "--by", "v", "--method", "trust me",
                              "--confirm-independent"], work)
            self.assertEqual(no_log.returncode, 1)
            self.assertEqual(sign(work).returncode, 0)
            self.assertEqual(run_dre(["check-proof"], work).returncode, 0)

            for rel in ("new/a.py", "oracle.py", "tests/test_a.py"):
                target = work / rel
                original = target.read_text(encoding="utf-8")
                target.write_text(original + "# post-sign edit\n", encoding="utf-8")
                bad = run_dre(["check-proof"], work)
                self.assertEqual(bad.returncode, 1, f"edit to {rel} not caught")
                self.assertIn(rel, bad.stdout)
                target.write_text(original, encoding="utf-8")
                self.assertEqual(run_dre(["check-proof"], work).returncode, 0)

            # A brand-new file after signing also breaks the binding.
            (work / "new" / "sneaky.py").write_text("X = 2\n", encoding="utf-8")
            self.assertEqual(run_dre(["check-proof"], work).returncode, 1)

    def test_pack_verifier_excludes_secrets_and_never_follows_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "proj"
            work.mkdir()
            make_lite_workspace(work)
            secret = "TOP-SECRET-VALUE-12345"
            (work / ".env").write_text(f"API_KEY={secret}\n", encoding="utf-8")
            (work / ".env.local").write_text(f"TOKEN={secret}\n", encoding="utf-8")
            (work / "deploy.pem").write_text(secret, encoding="utf-8")
            (work / "app_secret.txt").write_text(secret, encoding="utf-8")
            outside = Path(td) / "outside.txt"
            outside.write_text(secret, encoding="utf-8")
            (work / "leak.txt").symlink_to(outside)
            (work / "dangling.txt").symlink_to(Path(td) / "does-not-exist.txt")
            (work / "linked-dir").symlink_to(Path(td), target_is_directory=True)

            packet = Path(td) / "packet"
            pk = run_dre(["pack-verifier", "--out", str(packet), "--force"], work)
            self.assertEqual(pk.returncode, 0, pk.stdout + pk.stderr)
            self.assertIn("secrets_excluded=", pk.stdout)
            self.assertIn("symlinks_excluded=", pk.stdout)
            for p in packet.rglob("*"):
                self.assertFalse(p.is_symlink(), f"symlink leaked into packet: {p}")
                if p.is_file():
                    self.assertNotIn(secret, p.read_text(encoding="utf-8", errors="ignore"),
                                     f"secret leaked into packet file: {p}")
            for name in (".env", ".env.local", "deploy.pem", "app_secret.txt",
                         "leak.txt", "dangling.txt", "linked-dir"):
                self.assertFalse((packet / name).exists(), f"{name} should be excluded")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for install.sh (temp HOME, --project, sibling deps) and install.ps1 presence."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install.sh"
INSTALL_PS1 = ROOT / "install.ps1"
EXPECTED = ("dre", "dre-harvest", "dre-verify")


class InstallTests(unittest.TestCase):
    def _run(self, args: list[str], home: Path) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["HOME"] = str(home)
        if sys.platform != "win32":
            return subprocess.run(["bash", str(INSTALL), *args], env=env, text=True, capture_output=True, timeout=30)
        env["USERPROFILE"] = str(home)
        flag_map = {"--uninstall": "-Uninstall", "--dry-run": "-DryRun", "--force": "-Force",
                    "--no-deps": "-NoDeps", "--project": "-Project", "--dir": "-Dir",
                    "--skill": "-Skill", "--target": "-Target"}
        ps_args: list[str] = []
        copy_mode = "--copy" in args
        for a in args:
            if a == "--copy":
                continue  # ps1 copies by default; symlink is the opt-in
            ps_args.append(flag_map.get(a, a))
        if not copy_mode and "--uninstall" not in args:
            ps_args.append("-Symlink")  # match install.sh default mode
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL_PS1), *ps_args],
            env=env, text=True, capture_output=True, timeout=60)

    def test_default_install_all_targets_and_uninstall(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            home.mkdir()
            cp = self._run([], home)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            for rel in (".claude/skills", ".codex/skills", ".agents/skills"):
                for name in EXPECTED:
                    dest = home / rel / name
                    if sys.platform != "win32":
                        self.assertTrue(dest.is_symlink(), f"missing symlink {dest}")
                    else:
                        self.assertTrue(dest.exists(), f"missing install {dest}")
                    self.assertTrue((dest / "SKILL.md").is_file(), f"broken link {dest}")

            # Idempotent re-run succeeds
            self.assertEqual(self._run([], home).returncode, 0)

            # Uninstall removes cleanly
            rm = self._run(["--uninstall", "--force"] if sys.platform == "win32" else ["--uninstall"], home)
            self.assertEqual(rm.returncode, 0, rm.stderr)
            for rel in (".claude/skills", ".codex/skills", ".agents/skills"):
                for name in EXPECTED:
                    self.assertFalse((home / rel / name).exists())

    def test_project_mode_installs_claude_codex_and_agents(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            home.mkdir()
            proj = Path(td) / "my-repo"
            proj.mkdir()

            dry = self._run(["--project", str(proj), "--dry-run"], home)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((proj / ".claude").exists())
            self.assertFalse((proj / ".codex").exists())

            cp = self._run(["--project", str(proj), "--copy"], home)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            for rel in (".claude/skills", ".codex/skills", ".agents/skills"):
                for name in EXPECTED:
                    dest = proj / rel / name
                    self.assertTrue(dest.is_dir() and not dest.is_symlink(), f"missing dir {dest}")
                    self.assertTrue((dest / "SKILL.md").is_file())

            # Refuses overwriting real directory without --force
            self.assertNotEqual(self._run(["--project", str(proj), "--copy"], home).returncode, 0)

            # Succeeds with --force
            self.assertEqual(self._run(["--project", str(proj), "--copy", "--force"], home).returncode, 0)

            # --project combined with --target codex narrows destination cleanly
            proj2 = Path(td) / "codex-only"
            proj2.mkdir()
            self.assertEqual(self._run(["--project", str(proj2), "--target", "codex", "--copy"], home).returncode, 0)
            self.assertTrue((proj2 / ".codex/skills/dre/SKILL.md").is_file())
            self.assertFalse((proj2 / ".claude").exists())

    def test_sibling_skill_dependency_resolution(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            home.mkdir()
            dest = Path(td) / "skills"
            cp = self._run(["--dir", str(dest), "--skill", "dre-verify", "--copy"], home)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertIn("depends on sibling skill 'dre'", cp.stdout)
            self.assertTrue((dest / "dre" / "scripts" / "dre.py").is_file())
            self.assertTrue((dest / "dre-verify" / "SKILL.md").is_file())
            self.assertFalse((dest / "dre-harvest").exists())

            dest2 = Path(td) / "nodeps"
            cp2 = self._run(["--dir", str(dest2), "--skill", "dre-harvest", "--no-deps", "--copy"], home)
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            self.assertTrue((dest2 / "dre-harvest" / "SKILL.md").is_file())
            self.assertFalse((dest2 / "dre").exists())

    def test_windows_powershell_installer_structure(self):
        self.assertTrue(INSTALL_PS1.is_file(), "missing install.ps1")
        text = INSTALL_PS1.read_text(encoding="utf-8")
        for token in (".claude\\skills", ".codex\\skills", ".agents\\skills", "$Project", "$NoDeps", "$Symlink", "$Uninstall"):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

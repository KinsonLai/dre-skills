#!/usr/bin/env python3
"""Validate SKILL.md manifests, plugin manifests, SVG assets, docs/ Pages serving, community files, and README links."""
from __future__ import annotations

import functools
import http.server
import re
import subprocess
import sys
import threading
import unittest
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "scripts" / "validate_skills.py"
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


class SkillValidationTests(unittest.TestCase):
    def test_all_skills_and_plugin_manifests_pass_validator(self):
        cp = subprocess.run([sys.executable, str(VALIDATOR)], cwd=str(ROOT), text=True, capture_output=True, timeout=30)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        for name in ("dre", "dre-harvest", "dre-verify"):
            self.assertIn(f"OK: {name}", cp.stdout)
        self.assertIn(".claude-plugin/plugin.json + marketplace.json valid", cp.stdout)

    def test_svg_assets_are_valid_xml(self):
        svg_paths = [
            ROOT / "assets" / "demo-terminal.svg",
            ROOT / "assets" / "demo-terminal-animated.svg",
            ROOT / "assets" / "dre-workflow.svg",
            *sorted((ROOT / "assets" / "badges").glob("*.svg")),
        ]
        self.assertGreaterEqual(len(svg_paths), 8, "expected local badge SVGs under assets/badges/")
        for path in svg_paths:
            self.assertTrue(path.is_file(), f"missing {path}")
            tree = ET.fromstring(path.read_text(encoding="utf-8"))
            self.assertTrue(tree.tag.endswith("svg"), f"unexpected root tag {tree.tag}")

    def test_docs_pages_root_assets_mirrored_and_served_over_http(self):
        docs_dir = ROOT / "docs"
        docs_index = docs_dir / "index.html"
        self.assertTrue(docs_index.is_file(), "missing docs/index.html")
        self.assertTrue((docs_dir / ".nojekyll").is_file(), "missing docs/.nojekyll")

        html = docs_index.read_text(encoding="utf-8")
        css = (docs_dir / "style.css").read_text(encoding="utf-8")
        self.assertNotIn("<owner>", html, "docs/index.html must not contain unresolved <owner> placeholder")
        self.assertNotIn("../", html, "docs/index.html must not escape /docs root with ../")
        self.assertNotIn("../", css, "docs/style.css must not escape /docs root with ../")

        # Every asset in assets/ must be mirrored byte-for-byte under docs/assets/.
        for src in sorted((ROOT / "assets").rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(ROOT / "assets")
            mirrored = docs_dir / "assets" / rel
            self.assertTrue(mirrored.is_file(), f"missing mirrored docs asset: docs/assets/{rel}")
            self.assertEqual(src.read_bytes(), mirrored.read_bytes(), f"docs/assets/{rel} out of sync with assets/{rel}")

        # Serve docs/ as HTTP root (simulating GitHub Pages /docs) and verify every src/href resolves with HTTP 200.
        handler = functools.partial(_QuietHandler, directory=str(docs_dir))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                served_html = resp.read().decode("utf-8")
            refs = re.findall(r'(?:src|href)="([^"#]+)(?:#[^"]*)?"', served_html)
            self.assertTrue(refs, "expected local asset/link references in docs/index.html")
            for target in refs:
                if target.startswith(("http://", "https://", "mailto:", "data:")):
                    continue
                self.assertFalse(target.startswith("/"), f"docs ref should be relative: {target}")
                resolved = (docs_index.parent / target).resolve()
                self.assertIn(docs_dir.resolve(), (resolved, *resolved.parents), f"docs ref escapes /docs: {target}")
                url = f"http://127.0.0.1:{port}/{target}"
                with urllib.request.urlopen(url, timeout=5) as r:
                    body = r.read()
                    self.assertEqual(r.status, 200, f"HTTP {r.status} for {url}")
                    self.assertGreater(len(body), 0, f"empty body for {url}")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_community_and_launch_files_present(self):
        required = (
            "SECURITY.md",
            "CODE_OF_CONDUCT.md",
            "CONTRIBUTING.md",
            "CHANGELOG.md",
            "ROADMAP.md",
            ".github/ISSUE_TEMPLATE/config.yml",
            ".github/ISSUE_TEMPLATE/bug_report.yml",
            ".github/ISSUE_TEMPLATE/feature_request.yml",
            ".github/pull_request_template.md",
        )
        for rel in required:
            p = ROOT / rel
            self.assertTrue(p.is_file() and p.stat().st_size > 0, f"missing or empty {rel}")

    def test_readme_links_exist_and_no_owner_placeholder(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("<owner>", readme, "README.md must not contain unresolved <owner> placeholder")
        self.assertIn("https://github.com/KinsonLai/dre-skills.git", readme, "README.md must carry the live clone URL")

        for target in LINK_RE.findall(readme):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (ROOT / target).resolve()
            self.assertTrue(resolved.exists(), f"broken README link: {target}")
        for target in re.findall(r'!\[[^\]]*\]\(([^)]+)\)|src="([^"]+)"', readme):
            ref = target[0] or target[1]
            if ref.startswith(("http://", "https://", "data:")):
                continue
            resolved = (ROOT / ref).resolve()
            self.assertTrue(resolved.exists(), f"broken README image: {ref}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

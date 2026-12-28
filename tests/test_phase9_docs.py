# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Documentation accuracy checks (Phase 9).

These tests keep the public documentation synchronized with the code:
internal links resolve, version strings agree, the usage guide lists
every menu item, the CLI reference matches the real ``--help``, and
no document carries a Facebook link or a private-contact claim.
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = [
    "README.md",
    "INSTALL.md",
    "USAGE.md",
    "CLI_REFERENCE.md",
    "TROUBLESHOOTING.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "ARCHITECTURE.md",
    "DEVELOPMENT.md",
    "CHANGELOG.md",
]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class DocumentationTest(unittest.TestCase):
    def test_all_deliverable_docs_exist(self):
        for name in DOCS:
            self.assertTrue((ROOT / name).is_file(), name)

    def test_internal_markdown_links_resolve(self):
        for name in DOCS:
            for target in re.findall(r"\]\(([^)]+)\)", read(name)):
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                path = target.split("#", 1)[0]
                if path:
                    self.assertTrue((ROOT / path).exists(), f"{name} -> {target}")

    def test_version_strings_consistent(self):
        from insta_eye import __version__

        self.assertEqual(__version__, "5.1.0")
        for name in DOCS:
            for found in re.findall(r"INSTA EYE v(\d+\.\d+\.\d+)", read(name)):
                self.assertEqual(found, __version__, f"{name} mentions {found}")
        self.assertIn('version = "5.1.0"', read("pyproject.toml"))

    def test_usage_lists_every_menu_item(self):
        from insta_eye.ui import MENU

        usage = read("USAGE.md")
        readme = read("README.md")
        for number, label, _category in MENU:
            self.assertIn(f"[{number}] {label}", usage)
            self.assertIn(label, readme)

    def test_cli_reference_matches_help(self):
        result = subprocess.run(
            [sys.executable, "main.py", "--help"],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0)
        reference = read("CLI_REFERENCE.md")
        for option in ("--help", "--version", "--diagnostics"):
            self.assertIn(option, result.stdout)
            self.assertIn(option, reference)
        version = subprocess.run(
            [sys.executable, "main.py", "--version"],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(version.returncode, 0)
        self.assertIn(version.stdout.strip(), reference)
        bogus = subprocess.run(
            [sys.executable, "main.py", "--bogus"],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(bogus.returncode, 2)

    def test_no_facebook_link_or_private_contact_claim(self):
        # Phase 14 owner-approved exception: exactly one Facebook
        # URL may appear, the developer's personal profile, and
        # only in the About sections of README/USAGE.
        allowed = "https://www.facebook.com/profile.php?id=61597188071401"
        for name in DOCS:
            text = read(name).lower()
            self.assertEqual(
                text.count("facebook.com"),
                text.count(allowed) if name in ("README.md", "USAGE.md")
                else 0,
                name,
            )
            self.assertNotIn("email / phone extractor", text, name)
            self.assertNotIn("extract private", text, name)
            self.assertNotIn("private email", text.replace(
                "never document or imply private email", ""), name)

    def test_contact_and_credit_consistent(self):
        for name in DOCS:
            text = read(name)
            self.assertIn("DARK IBRAHIM", text, name)
            for handle in re.findall(r"@[A-Za-z0-9_]+", text):
                if handle.lower() not in ("@username", "@instaeye", "@mentions"):
                    # Personal contact, plus the Phase 14 About
                    # handles, each clearly labelled by kind:
                    # channel, group, Instagram and TikTok.
                    self.assertIn(
                        handle,
                        ("@Hunter_1B4H14", "@Darkhunterhex",
                         "@DarkSovereign1", "@darkibrahim20",
                         "@bughunter82"),
                        f"{name}: {handle}",
                    )

    def test_readme_badge_test_count_matches_suite(self):
        # The badge only moves after a comprehensive suite run;
        # targeted additions must never inflate it unverified.
        badge = re.search(r"Tests-(\d+)_Passing", read("README.md"))
        self.assertIsNotNone(badge)
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        self.assertLessEqual(int(badge.group(1)), suite.countTestCases())

    def test_license_consistent(self):
        self.assertIn("Free Personal Use, Source-Available Proprietary License", read("LICENSE"))
        self.assertIn("Copyright (c) 2024-2026 DARK IBRAHIM", read("LICENSE"))
        self.assertIn('license = { text = "CUSTOM-PROPRIETARY" }', read("pyproject.toml"))
        self.assertIn("License-Custom_Proprietary", read("README.md"))
        self.assertIn("Third-party dependencies keep their own licenses",
                      read("README.md"))

    def test_no_logo_image_reference(self):
        for name in DOCS:
            self.assertNotIn("logo.jpg", read(name), name)

    def test_install_commands_use_interpreter_pip(self):
        for name in ("README.md", "INSTALL.md", "CONTRIBUTING.md",
                     "DEVELOPMENT.md", "TROUBLESHOOTING.md"):
            for line in read(name).splitlines():
                stripped = line.strip()
                if stripped.startswith("pip install"):
                    self.fail(f"{name}: bare pip command: {stripped}")


if __name__ == "__main__":
    unittest.main()

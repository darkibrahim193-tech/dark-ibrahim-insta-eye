# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 8: cross-platform compatibility and installation tests."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from insta_eye.config import Config, load_config, save_config
from insta_eye.dependencies import (
    check_dependency,
    detect_environment,
    diagnostics,
    format_diagnostics,
    install_command,
)

ROOT = Path(__file__).resolve().parent.parent


class TestEnvironmentDetection(unittest.TestCase):
    def test_termux_detected_from_prefix(self):
        env = detect_environment(
            env={"PREFIX": "/data/data/com.termux/files/usr"},
            system="Linux", machine="aarch64", prefix="/data/data/com.termux/files/usr",
        )
        self.assertIn("Termux", env["environment"])
        self.assertEqual(env["architecture"], "arm64")

    def test_termux_detected_from_version_var(self):
        env = detect_environment(
            env={"TERMUX_VERSION": "0.118"}, system="Linux",
            machine="aarch64", prefix="/usr",
        )
        self.assertIn("Termux", env["environment"])

    def test_nethunter_detected(self):
        env = detect_environment(
            env={"HOSTNAME": "kali"}, system="Linux",
            machine="aarch64", prefix="/data/local/nhsystem/kali-arm64/usr",
        )
        self.assertIn("NetHunter", env["environment"])

    def test_plain_linux_x86_64(self):
        env = detect_environment(
            env={}, system="Linux", machine="x86_64", prefix="/usr"
        )
        self.assertEqual(env["environment"], "Linux")
        self.assertEqual(env["architecture"], "x86_64")

    def test_unknown_system_reported_honestly(self):
        env = detect_environment(
            env={}, system="Plan9", machine="sparc", prefix="/usr"
        )
        self.assertEqual(env["environment"], "Plan9")
        self.assertEqual(env["architecture"], "sparc")


class TestDependencyRoles(unittest.TestCase):
    def test_rich_and_pyfiglet_are_optional(self):
        for name in ("rich", "pyfiglet"):
            result = check_dependency(
                name, find_spec_fn=lambda m: None
            )
            self.assertEqual(result["role"], "optional")
            self.assertEqual(result["status"], "missing")

    def test_instaloader_and_requests_are_required(self):
        for name in ("instaloader", "requests"):
            result = check_dependency(
                name, find_spec_fn=lambda m: None
            )
            self.assertEqual(result["role"], "required")

    def test_install_command_uses_given_interpreter(self):
        command = install_command("/opt/my python/bin/python3")
        self.assertIn("-m pip install -r requirements.txt", command)
        self.assertIn("'/opt/my python/bin/python3'", command)

    def test_diagnostics_has_environment_and_pip(self):
        info = diagnostics()
        self.assertIn("environment", info)
        self.assertIn("architecture", info)
        self.assertIn("pip_version", info)
        text = format_diagnostics(info)
        self.assertIn("Environment", text)
        self.assertIn("(optional)", text)


class TestPathsAndStartup(unittest.TestCase):
    def test_unicode_and_space_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "আমার ফোল্ডার test"
            folder.mkdir()
            cfg_path = folder / "config.json"
            save_config(Config(posts_limit=7), cfg_path)
            loaded = load_config(cfg_path)
            self.assertEqual(loaded.posts_limit, 7)

    def test_restricted_directory_config_fails_safely(self):
        # A directory where the config file should be: load must fall
        # back to defaults instead of crashing (permission stand-in
        # that also works when tests run as root).
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.mkdir()
            loaded = load_config(cfg_path)
            self.assertEqual(loaded.posts_limit, Config().posts_limit)

    def _run(self, args, cwd):
        return subprocess.run(
            [sys.executable] + args, cwd=str(cwd),
            capture_output=True, text=True, timeout=60,
            env={**os.environ, "NO_COLOR": "1"},
        )

    def test_module_execution_version(self):
        result = self._run(["-m", "insta_eye", "--version"], ROOT)
        self.assertEqual(result.returncode, 0)
        self.assertIn("INSTA EYE v", result.stdout)

    def test_main_py_from_other_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._run([str(ROOT / "main.py"), "--version"], tmp)
            self.assertEqual(result.returncode, 0)
            self.assertIn("INSTA EYE v", result.stdout)

    def test_help_and_diagnostics_exit_zero_no_menu(self):
        for flag in ("--help", "--diagnostics"):
            result = self._run([str(ROOT / "main.py"), flag], ROOT)
            self.assertEqual(result.returncode, 0, flag)
            self.assertNotIn("MAIN MENU", result.stdout)

    def test_optional_dependency_fallback_importable(self):
        # ui must import and render plain text with or without rich.
        from insta_eye import ui

        self.assertIsInstance(ui.RICH_AVAILABLE, bool)
        summary = ui.dependency_summary()
        self.assertIn("ready", summary)


if __name__ == "__main__":
    unittest.main()

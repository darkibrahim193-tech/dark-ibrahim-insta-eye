# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 3 platform regression tests (mocked, no network)."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_tool(args, inp, env_extra=None):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "main.py", *args],
        input=inp,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        env=env,
        timeout=30,
    )


class NarrowTerminalTests(unittest.TestCase):
    def test_banner_panel_fits_40_columns(self):
        result = run_tool([], "99\n", {"COLUMNS": "40"})
        self.assertEqual(result.returncode, 0, result.stderr)
        # Rich panels use rounded box chars, the plain fallback
        # uses +/|; either way the panel must exist and fit.
        panel_lines = [
            line
            for line in result.stdout.splitlines()
            if line.startswith(("+", "|", "\u256d", "\u2502", "\u2570"))
        ]
        self.assertTrue(panel_lines)
        for line in result.stdout.splitlines():
            self.assertLessEqual(len(line), 40, line)

    def test_menu_numbers_visible_at_40_columns(self):
        result = run_tool([], "99\n", {"COLUMNS": "40"})
        for number in ("1", "5", "13", "99"):
            self.assertIn(number, result.stdout)


class EnvironmentEdgeTests(unittest.TestCase):
    def test_diagnostics_without_home(self):
        env = dict(os.environ)
        env.pop("HOME", None)
        result = subprocess.run(
            [sys.executable, "main.py", "--diagnostics"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Python in use", result.stdout)

    def test_eof_exits_cleanly(self):
        result = run_tool([], "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_invalid_then_exit(self):
        result = run_tool([], "xyz\n\n99\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Invalid choice", result.stdout)


if __name__ == "__main__":
    unittest.main()

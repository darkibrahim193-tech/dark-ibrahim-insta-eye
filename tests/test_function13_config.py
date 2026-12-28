# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 13 (Configuration Manager) tests.

Local temp dirs only: no network, no live Instagram. Covers the
resolved-path settings view with environment-override indicators,
coded invalid edits, directory-change copy offers (accept/decline,
collision and symlink skips, session files owner-only), reset to
defaults with confirmation, and coded atomic-save failure.
"""

import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config, env_override_names  # noqa: E402
from insta_eye.storage import (  # noqa: E402
    copy_directory_contents,
    copy_session_files,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Harness:
    def __init__(self, tmp, answers=(), width=100, config=None):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=self.buf, width=width, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=self.buf, width=width)
        session = MagicMock()
        session.is_logged_in = False
        session.logged_in_as = None
        config = config or Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp / "session"),
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def output(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


class SettingsViewTests(unittest.TestCase):
    def test_view_resolved_paths_env_indicator_all_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["5"])
            try:
                with patch.dict(
                    os.environ,
                    {"INSTA_EYE_POSTS_LIMIT": "9"},
                    clear=False,
                ):
                    harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("Config file", out)
                self.assertIn(str(Path(tmp) / "config.json"), out)
                self.assertIn(str(Path(tmp) / "output"), out)
                self.assertIn(str(Path(tmp) / "session"), out)
                self.assertIn(
                    "INSTA_EYE_POSTS_LIMIT override in force", out
                )
                for key in Config().to_dict():
                    self.assertIn(key, out)
                self.assertIn("keep_original_filename", out)
            finally:
                harness.close()

    def test_view_fits_40_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["5"], width=40)
            try:
                harness.app.configuration_manager()
                raw = ANSI_RE.sub("", harness.buf.getvalue())
                for line in raw.splitlines():
                    self.assertLessEqual(len(line), 40, line)
            finally:
                harness.close()

    def test_env_override_names_only(self):
        names = env_override_names(
            {"INSTA_EYE_LOG_LEVEL": "DEBUG", "INSTA_EYE_X": "1",
             "INSTA_EYE_POSTS_LIMIT": "  "}
        )
        self.assertEqual(
            names, {"log_level": "INSTA_EYE_LOG_LEVEL"}
        )


class EditTests(unittest.TestCase):
    def test_edit_valid_int_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["1", "posts_limit", "12", "y"]
            )
            try:
                harness.app.configuration_manager()
                self.assertEqual(harness.app.config.posts_limit, 12)
                saved = json.loads(
                    (Path(tmp) / "config.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(saved["posts_limit"], 12)
            finally:
                harness.close()

    def test_edit_invalid_values_coded_nothing_saved(self):
        cases = [
            (["1", "nope", "1"], "Unknown setting"),
            (["1", "posts_limit", "abc"], "needs a number"),
            (["1", "posts_limit", "999"], "between 1 and 50"),
            (["1", "log_level", "LOUD"], "log_level must be"),
            (["1", "keep_original_filename", "maybe"],
             "true or false"),
            (["1", "report_dir", ""], "needs a value"),
        ]
        for answers, fragment in cases:
            with tempfile.TemporaryDirectory() as tmp:
                harness = Harness(tmp, answers=answers)
                try:
                    harness.app.configuration_manager()
                    out = harness.output()
                    self.assertIn("[IE-1003]", out, answers)
                    self.assertIn(fragment, out, answers)
                    self.assertFalse(
                        (Path(tmp) / "config.json").exists()
                    )
                finally:
                    harness.close()

    def test_save_failure_coded_config_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["1", "posts_limit", "12", "y"]
            )
            try:
                with patch(
                    "insta_eye.app.save_config",
                    side_effect=PermissionError("read-only"),
                ):
                    harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("Could not save configuration", out)
                self.assertRegex(out, r"\[IE-\d{4}\]")
                self.assertEqual(harness.app.config.posts_limit, 5)
            finally:
                harness.close()


class DirectoryChangeTests(unittest.TestCase):
    def test_report_dir_change_copy_accepted_originals_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "output"
            (old / "user").mkdir(parents=True)
            (old / "user" / "report.txt").write_text(
                "hello", encoding="utf-8"
            )
            new = Path(tmp) / "new-output"
            harness = Harness(
                tmp, answers=["1", "report_dir", str(new), "y", "y"]
            )
            try:
                harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("Existing files stay", out)
                self.assertIn("Copied 1 file(s)", out)
                self.assertEqual(
                    (new / "user" / "report.txt").read_text(
                        encoding="utf-8"
                    ),
                    "hello",
                )
                self.assertTrue(
                    (old / "user" / "report.txt").exists()
                )
                self.assertEqual(
                    harness.app.config.report_dir, str(new)
                )
            finally:
                harness.close()

    def test_report_dir_change_copy_declined(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "output"
            old.mkdir()
            (old / "report.txt").write_text("x", encoding="utf-8")
            new = Path(tmp) / "new-output"
            harness = Harness(
                tmp, answers=["1", "report_dir", str(new), "y", "n"]
            )
            try:
                harness.app.configuration_manager()
                self.assertIn("Copy skipped", harness.output())
                self.assertFalse((new / "report.txt").exists())
                self.assertTrue((old / "report.txt").exists())
                self.assertEqual(
                    harness.app.config.report_dir, str(new)
                )
            finally:
                harness.close()

    def test_session_dir_change_copies_only_session_files_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "session"
            old.mkdir()
            secret = old / "session-dark.ibrahim"
            secret.write_text("SECRET-CONTENTS", encoding="utf-8")
            os.chmod(secret, 0o600)
            (old / "notes.txt").write_text("n", encoding="utf-8")
            new = Path(tmp) / "new-session"
            harness = Harness(
                tmp, answers=["1", "session_dir", str(new), "y", "y"]
            )
            try:
                harness.app.configuration_manager()
                out = harness.output()
                self.assertNotIn("SECRET-CONTENTS", out)
                copied = new / "session-dark.ibrahim"
                self.assertTrue(copied.exists())
                self.assertFalse((new / "notes.txt").exists())
                self.assertTrue(secret.exists())
                if os.name == "posix":
                    mode = stat.S_IMODE(copied.stat().st_mode)
                    self.assertEqual(mode, 0o600)
            finally:
                harness.close()

    def test_same_resolved_dir_no_copy_offer(self):
        with tempfile.TemporaryDirectory() as tmp:
            same = str(Path(tmp) / "output")
            harness = Harness(
                tmp, answers=["1", "report_dir", same + "/", "y"]
            )
            try:
                harness.app.configuration_manager()
                self.assertNotIn("Copy", harness.output())
            finally:
                harness.close()


class CopyHelperTests(unittest.TestCase):
    def test_collision_and_symlink_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dst = Path(tmp) / "dst"
            src.mkdir()
            dst.mkdir()
            (src / "a.txt").write_text("new", encoding="utf-8")
            (dst / "a.txt").write_text("old", encoding="utf-8")
            (src / "b.txt").write_text("b", encoding="utf-8")
            try:
                (src / "link.txt").symlink_to(src / "b.txt")
                (src / "linkdir").symlink_to(src)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            summary = copy_directory_contents(src, dst)
            self.assertEqual(summary["copied"], 1)
            self.assertEqual(summary["skipped_existing"], 1)
            self.assertGreaterEqual(summary["skipped_symlink"], 2)
            self.assertEqual(
                (dst / "a.txt").read_text(encoding="utf-8"), "old"
            )
            self.assertFalse((dst / "link.txt").exists())

    def test_copy_bounded_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dst = Path(tmp) / "dst"
            src.mkdir()
            for index in range(3):
                (src / f"f{index}.txt").write_text(
                    "x" * 10, encoding="utf-8"
                )
            summary = copy_directory_contents(
                src, dst, max_files=2
            )
            self.assertTrue(summary["truncated"])
            self.assertEqual(summary["copied"], 2)
            summary = copy_session_files(src, dst)
            self.assertEqual(summary["copied"], 0)


class ResetTests(unittest.TestCase):
    def test_reset_confirm_restores_defaults_keeps_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=str(Path(tmp) / "session"),
                posts_limit=42,
            )
            report = Path(tmp) / "output" / "r.txt"
            report.parent.mkdir(parents=True)
            report.write_text("keep", encoding="utf-8")
            harness = Harness(
                tmp, answers=["4", "y"], config=config
            )
            try:
                harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("reset to defaults", out)
                saved = json.loads(
                    (Path(tmp) / "config.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(saved["posts_limit"], 5)
                self.assertEqual(saved["report_dir"], "output")
                self.assertTrue(report.exists())
            finally:
                harness.close()

    def test_reset_cancel_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=str(Path(tmp) / "session"),
                posts_limit=42,
            )
            harness = Harness(
                tmp, answers=["4", ""], config=config
            )
            try:
                harness.app.configuration_manager()
                self.assertIn("Reset cancelled", harness.output())
                self.assertEqual(harness.app.config.posts_limit, 42)
                self.assertFalse(
                    (Path(tmp) / "config.json").exists()
                )
            finally:
                harness.close()

    def test_reset_env_override_still_wins_and_shown(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["4", "y"])
            try:
                with patch.dict(
                    os.environ,
                    {"INSTA_EYE_POSTS_LIMIT": "7"},
                    clear=False,
                ):
                    harness.app.configuration_manager()
                out = harness.output()
                self.assertIn(
                    "Environment overrides still in force", out
                )
                self.assertIn("INSTA_EYE_POSTS_LIMIT", out)
                self.assertEqual(harness.app.config.posts_limit, 7)
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()

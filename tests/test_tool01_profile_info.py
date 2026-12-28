# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 01 (Profile Info Scraper) independent-audit regression tests.

Mocked profile/session only: no live Instagram, no credentials.
Covers audit findings beyond the Function 01 suite: terminal
escape/bidi text in the saved TXT report, unavailable username
display, output-folder failures, hostile server username,
negative counts, untrusted-text bounds and file permissions.
"""

import io
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.profile import fmt_num, profile_to_dict  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="Cyber Security Expert",
        external_url="https://example.com",
        followers=1000,
        followees=100,
        mediacount=25,
        is_private=False,
        is_verified=False,
        is_business_account=True,
        profile_pic_url="https://example.com/pic.jpg",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class Harness:
    def __init__(self, tmp, answers=(), width=80):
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
        config = Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp),
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        answer = self.answers.pop(0) if self.answers else ""
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def output(self):
        return ANSI_RE.sub("", self.buf.getvalue())

    def close(self):
        ui.console = self.old_console


class Tool01AuditTests(unittest.TestCase):
    def run_handler(self, tmp, answers, profile=None):
        harness = Harness(tmp, answers=answers)
        try:
            with patch.object(
                harness.app, "get_profile",
                return_value=profile if profile is not None
                else fake_profile(),
            ) as fetch:
                harness.app.profile_info()
            return harness, fetch
        except Exception:
            harness.close()
            raise

    def test_txt_report_has_no_terminal_escapes_or_bidi(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(
                biography="hi\x1b[31mRED\x1b]8;;http://evil\x07x"
                          "\x1b]8;;\x07 ‮evil",
                full_name="A‮B\x07",
            )
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""], profile=profile
            )
            try:
                info = (
                    Path(tmp) / "output" / "dark.ibrahim"
                    / "dark.ibrahim_info.txt"
                )
                raw = info.read_bytes()
                self.assertNotIn(b"\x1b", raw)
                self.assertNotIn("‮".encode("utf-8"), raw)
                self.assertIn("RED", raw.decode("utf-8"))
            finally:
                harness.close()

    def test_unavailable_username_never_shown_as_bare_at(self):
        class NoUser:
            full_name = "N"
            userid = 1
            biography = "b"
            external_url = ""
            followers = 1
            followees = 1
            mediacount = 1
            is_private = False
            is_verified = False
            is_business_account = False
            profile_pic_url = "u"

            @property
            def username(self):
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""], profile=NoUser()
            )
            try:
                out = " ".join(harness.output().split())
                self.assertNotIn("Profile @ ", out)
                self.assertIn("Username", out)
                self.assertIn("Unavailable", out)
                self.assertIn("Snapshot skipped", out)
            finally:
                harness.close()

    def test_symlinked_user_folder_refused_with_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            outside.mkdir()
            out_dir = Path(tmp) / "output"
            out_dir.mkdir()
            (out_dir / "dark.ibrahim").symlink_to(
                outside, target_is_directory=True
            )
            harness, _ = self.run_handler(tmp, ["dark.ibrahim", ""])
            try:
                self.assertEqual(list(outside.iterdir()), [])
                self.assertIn("[IE-6006]", harness.output())
            finally:
                harness.close()

    def test_report_dir_is_a_file_is_coded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "output").write_text("x", encoding="utf-8")
            harness, _ = self.run_handler(tmp, ["dark.ibrahim", ""])
            try:
                self.assertIn("[IE-6006]", harness.output())
            finally:
                harness.close()

    def test_hostile_server_username_snapshot_skipped_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""],
                profile=fake_profile(username="../../evil"),
            )
            try:
                out = harness.output()
                self.assertIn("Saved to", out)
                self.assertRegex(out, r"\[IE-\d{4}\]")
                self.assertFalse((Path(tmp) / "evil").exists())
            finally:
                harness.close()

    def test_negative_counts_are_unavailable_not_real(self):
        data = profile_to_dict(fake_profile(
            userid=-5, followers=-100, followees=-1, mediacount=-2,
        ))
        self.assertIsNone(data["userid"])
        self.assertIsNone(data["followers"])
        self.assertIsNone(data["following"])
        self.assertIsNone(data["posts"])
        self.assertEqual(fmt_num(-100), "N/A")
        self.assertEqual(fmt_num(0), "0")

    def test_untrusted_text_is_bounded(self):
        data = profile_to_dict(fake_profile(
            biography="b" * 1_000_000, full_name="n" * 100_000,
        ))
        self.assertLessEqual(len(data["biography"]), 10000)
        self.assertLessEqual(len(data["full_name"]), 10000)

    @unittest.skipUnless(os.name == "posix", "POSIX modes only")
    def test_info_and_snapshot_files_are_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(tmp, ["dark.ibrahim", ""])
            try:
                folder = Path(tmp) / "output" / "dark.ibrahim"
                info = folder / "dark.ibrahim_info.txt"
                snapshots = list(
                    (folder / "snapshots").glob("snapshot-*.json")
                )
                self.assertEqual(len(snapshots), 1)
                for path in (info, snapshots[0]):
                    mode = stat.S_IMODE(path.stat().st_mode)
                    self.assertEqual(mode & 0o077, 0, oct(mode))
            finally:
                harness.close()

    def test_keyboard_interrupt_at_save_prompt_returns_to_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", KeyboardInterrupt()]
            )
            try:
                with patch.object(
                    harness.app, "get_profile",
                    return_value=fake_profile(),
                ):
                    self.assertTrue(harness.app.dispatch("1"))
                self.assertIn("interrupted", harness.output().lower())
            finally:
                harness.close()

    def test_missing_dependency_shows_install_guidance(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim"])
            try:
                missing = {
                    "status": "missing", "version": None,
                    "required": "", "detail": "",
                }
                with patch(
                    "insta_eye.app.dependency_ready", return_value=False
                ), patch(
                    "insta_eye.dependencies.check_dependency",
                    return_value=missing,
                ):
                    harness.app.profile_info()
                out = harness.output()
                self.assertIn("instaloader", out)
                self.assertIn("[IE-4001]", out)
                self.assertIn("pip install", out)
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()

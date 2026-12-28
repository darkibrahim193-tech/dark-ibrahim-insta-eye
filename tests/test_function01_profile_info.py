# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 01 (Profile Info Scraper) handler tests.

Mocked profile/session only: no live Instagram, no credentials.
Covers the availability summary line, the txt/json save-format
choice, collision-safe saving, snapshot skip, write failures and
error-code surfacing with return to the menu.
"""

import io
import json
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="Cyber Security Expert — ঢাকা",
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


class RestrictedProfile:
    username = "dark.ibrahim"
    full_name = "DARK IBRAHIM"
    userid = 12345
    biography = ""
    followers = 1000
    followees = 100
    mediacount = 25
    is_private = False
    is_verified = False
    is_business_account = True
    profile_pic_url = "https://example.com/pic.jpg"

    @property
    def external_url(self):
        raise LoginRequiredException("login")


class LoginRequiredException(Exception):
    pass


class ProfileNotFoundException(Exception):
    pass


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
        return self.answers.pop(0) if self.answers else ""

    def output(self):
        return ANSI_RE.sub("", self.buf.getvalue())

    def close(self):
        ui.console = self.old_console


class ProfileInfoHandlerTests(unittest.TestCase):
    def run_handler(self, tmp, answers, profile=None, width=80):
        harness = Harness(tmp, answers=answers, width=width)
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

    def test_happy_path_txt_default_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, fetch = self.run_handler(
                tmp, ["dark.ibrahim", ""]
            )
            try:
                out = harness.output()
                self.assertEqual(fetch.call_count, 1)
                self.assertIn("Fields: 12/12 available (100.0%)", out)
                self.assertIn("0 empty, 0 restricted, 0 unavailable", " ".join(out.split()))
                info = (
                    Path(tmp) / "output" / "dark.ibrahim"
                    / "dark.ibrahim_info.txt"
                )
                self.assertTrue(info.is_file())
                text = info.read_text(encoding="utf-8")
                self.assertIn("DARK IBRAHIM INSTA EYE - Profile Info", text)
                self.assertIn("ঢাকা", text)
                self.assertIn("Fields", text)
                snapshots = list(
                    (Path(tmp) / "output" / "dark.ibrahim"
                     / "snapshots").glob("snapshot-*.json")
                )
                self.assertEqual(len(snapshots), 1)
                self.assertIn("snapshot saved", out)
            finally:
                harness.close()

    def test_json_choice_uses_report_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["https://www.instagram.com/dark.ibrahim/", "json"]
            )
            try:
                info = (
                    Path(tmp) / "output" / "dark.ibrahim"
                    / "dark.ibrahim_info.json"
                )
                self.assertTrue(info.is_file())
                payload = json.loads(info.read_text(encoding="utf-8"))
                self.assertEqual(payload["schema_version"], 1)
                self.assertEqual(payload["target"], "@dark.ibrahim")
                self.assertEqual(payload["source"], "public profile")
                self.assertIn("unavailable", payload)
                self.assertIn("warnings", payload)
                self.assertIn("limitations", payload)
                observations = payload["observations"]
                self.assertEqual(
                    observations["profile"]["username"], "dark.ibrahim"
                )
                self.assertEqual(
                    observations["fields"]["biography"]["availability"],
                    "available",
                )
                self.assertEqual(
                    observations["metadata_completeness"]["available"], 12
                )
                self.assertIn("ঢাকা", info.read_text(encoding="utf-8"))
                self.assertNotIn(
                    "password", info.read_text(encoding="utf-8").lower()
                )
            finally:
                harness.close()

    def test_invalid_save_format_feedback_then_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", "xml", "txt"]
            )
            try:
                out = harness.output()
                self.assertIn("[IE-1003] Invalid save format", out)
                info = (
                    Path(tmp) / "output" / "dark.ibrahim"
                    / "dark.ibrahim_info.txt"
                )
                self.assertTrue(info.is_file())
            finally:
                harness.close()

    def test_existing_info_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "output" / "dark.ibrahim"
            folder.mkdir(parents=True)
            existing = folder / "dark.ibrahim_info.txt"
            existing.write_text("owner data\n", encoding="utf-8")
            harness, _ = self.run_handler(tmp, ["dark.ibrahim", ""])
            try:
                self.assertEqual(
                    existing.read_text(encoding="utf-8"), "owner data\n"
                )
                self.assertTrue(
                    (folder / "dark.ibrahim_info_1.txt").is_file()
                )
                self.assertIn("dark.ibrahim_info_1.txt", harness.output())
            finally:
                harness.close()

    def test_restricted_field_summary_and_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""], profile=RestrictedProfile()
            )
            try:
                out = harness.output()
                self.assertIn(
                    "Unavailable (login required - use option [7] first)",
                    " ".join(out.split()),
                )
                self.assertIn("1 empty, 1 restricted, 0 unavailable", " ".join(out.split()))
                self.assertIn("Fields: 10/12 available", out)
            finally:
                harness.close()

    def test_summary_fits_40_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""], width=40
            )
            try:
                for line in harness.output().splitlines():
                    # Display width: combining marks take no cell.
                    width = sum(
                        1 for ch in line
                        if unicodedata.category(ch)
                        not in ("Mn", "Mc", "Me")
                    )
                    self.assertLessEqual(width, 40, line)
                self.assertIn("Fields:", harness.output())
            finally:
                harness.close()

    def test_snapshot_skipped_when_username_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["dark.ibrahim", ""],
                profile=fake_profile(username=""),
            )
            try:
                out = harness.output()
                self.assertIn("Snapshot skipped", out)
                snapshots = list(
                    (Path(tmp) / "output").rglob("snapshot-*.json")
                )
                self.assertEqual(snapshots, [])
            finally:
                harness.close()

    def test_write_error_shows_code_and_still_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", ""])
            try:
                with patch.object(
                    harness.app, "get_profile",
                    return_value=fake_profile(),
                ), patch(
                    "insta_eye.app.write_lines",
                    side_effect=OSError("disk full"),
                ):
                    harness.app.profile_info()
                out = harness.output()
                self.assertRegex(out, r"\[IE-\d{4}\]")
                self.assertIn("snapshot saved", out)
            finally:
                harness.close()

    def test_snapshot_write_error_is_warning_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", ""])
            try:
                with patch.object(
                    harness.app, "get_profile",
                    return_value=fake_profile(),
                ), patch(
                    "insta_eye.app.save_snapshot",
                    side_effect=OSError("read-only"),
                ):
                    harness.app.profile_info()
                out = harness.output()
                self.assertRegex(out, r"\[IE-\d{4}\]")
                self.assertIn("Saved to", out)
            finally:
                harness.close()

    def test_blank_username_cancels_without_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=[""])
            try:
                with patch.object(harness.app, "get_profile") as fetch:
                    harness.app.profile_info()
                fetch.assert_not_called()
                self.assertIn("CANCELLED", harness.output())
            finally:
                harness.close()

    def test_invalid_username_and_url_show_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["bad name!", "https://example.com/x", ""]
            )
            try:
                with patch.object(harness.app, "get_profile") as fetch:
                    harness.app.profile_info()
                fetch.assert_not_called()
                out = harness.output()
                self.assertIn("[IE-1001]", out)
                self.assertIn("[IE-1002]", out)
            finally:
                harness.close()

    def test_profile_not_found_returns_to_menu_with_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim"])
            try:
                with patch.object(
                    InstaEyeApp, "_loader_ready", return_value=True
                ), patch.dict(
                    sys.modules,
                    {"instaloader": MagicMock()},
                ):
                    import instaloader

                    instaloader.Profile.from_username.side_effect = (
                        ProfileNotFoundException("not found")
                    )
                    self.assertTrue(harness.app.dispatch("1"))
                out = harness.output()
                self.assertRegex(out, r"\[IE-\d{4}\]")
                self.assertIn("Next:", out)
            finally:
                harness.close()

    def test_login_required_fetch_error_shows_guidance(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim"])
            try:
                with patch.object(
                    InstaEyeApp, "_loader_ready", return_value=True
                ), patch.dict(
                    sys.modules,
                    {"instaloader": MagicMock()},
                ):
                    import instaloader

                    instaloader.Profile.from_username.side_effect = (
                        LoginRequiredException("login")
                    )
                    self.assertTrue(harness.app.dispatch("1"))
                out = harness.output()
                self.assertIn("[IE-2002]", out)
                self.assertIn("Next:", out)
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()

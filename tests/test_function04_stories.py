# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 04 (Download Stories) handler tests.

Mocked story/highlight iterators and loader only: no live
Instagram. Covers the pre-flight summary and cancel path, scope
choice (active/highlights/both), per-item progress with elapsed
time, SHA-256 resume-skip of already-verified files, distinct
outcomes for no-stories vs login-required vs session-expired vs
restricted vs rate-limited vs checkpoint, partial failures, the
100-item safety cap, and interruption summaries. Empty or
signature-mismatched files never count as verified and are never
skipped.
"""

import io
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
JPEG = (
    b"\xff\xd8\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03"
    b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xfb"
    b"\xff\x00\xd2\xff\xd9"
)
MP4 = (
    b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    b"\x00\x00\x00\x08moov"
    b"\x00\x00\x00\x10mdat" + b"\x00" * 8
)


class TooManyRequestsException(Exception):
    pass


class LoginRequiredException(Exception):
    pass


class PrivateProfileNotFollowedException(Exception):
    pass


class ConnectionException(Exception):
    pass


def fake_item(shortcode="STORY1234", day=2, is_video=False):
    return SimpleNamespace(
        shortcode=shortcode,
        mediaid=987654321,
        is_video=is_video,
        date_utc=datetime(2026, 1, day, 3, 4, 5, tzinfo=timezone.utc),
    )


def stem_for(item):
    return item.date_utc.strftime("%Y-%m-%d_%H-%M-%S_UTC")


def fake_container(items=(), itemcount="auto"):
    container = SimpleNamespace()
    if itemcount == "auto":
        container.itemcount = len(list(items))
    elif itemcount is not None:
        container.itemcount = itemcount
    container.get_items = lambda: iter(list(items))
    return container


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="",
        external_url="",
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
    def __init__(self, tmp, answers=(), logged_in=True):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=self.buf, width=80, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=self.buf, width=80)
        session = MagicMock()
        session.is_logged_in = logged_in
        session.logged_in_as = "dark.ibrahim" if logged_in else None
        session.loader.format_filename.return_value = None
        self.session = session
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

    def flat(self):
        return " ".join(self.output().split())

    def target(self, name="stories"):
        return self.tmp / "output" / "dark.ibrahim" / name

    def close(self):
        ui.console = self.old_console

    def run(self, profile=None):
        with patch.object(
            self.app, "get_profile",
            return_value=profile if profile is not None else fake_profile(),
        ):
            self.app.download_stories()


def saver(suffix=".jpg", body=JPEG):
    """download_storyitem side effect writing one media file."""
    def _save(item, target):
        folder = Path(target)
        (folder / f"{stem_for(item)}{suffix}").write_bytes(body)
        return True
    return _save


class PreflightTests(unittest.TestCase):
    def test_preflight_summary_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", "n"])
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("Pre-flight", out)
                self.assertIn("Active stories", out)
                self.assertIn("Destination", out)
                self.assertIn("Logged in as @dark.ibrahim", out)
                self.assertIn("Safety cap", out)
                self.assertIn("100 item(s)", out)
                self.assertIn("Download cancelled", out)
                harness.session.loader.get_stories.assert_not_called()
                harness.session.loader.download_storyitem.assert_not_called()
                self.assertFalse(harness.target().exists())
            finally:
                harness.close()

    def test_invalid_scope_reprompts_with_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "9", "n"])
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-1003] Invalid choice", out)
                self.assertIn("Download cancelled", out)
                harness.session.loader.get_stories.assert_not_called()
            finally:
                harness.close()

    def test_invalid_username_code_then_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["bad name!", ""])
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-1001] Invalid username", out)
                harness.session.loader.get_stories.assert_not_called()
            finally:
                harness.close()

    def test_login_required_when_login_declined(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "", "n"], logged_in=False,
            )
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-2002] Stories need a login", out)
                self.assertNotIn("No active stories", out)
                harness.session.loader.get_stories.assert_not_called()
            finally:
                harness.close()

    def test_userid_restricted_shows_code_not_empty(self):
        class RestrictedProfile:
            username = "dark.ibrahim"
            full_name = "DARK IBRAHIM"
            biography = ""
            external_url = ""
            followers = 1000
            followees = 100
            mediacount = 25
            is_private = False
            is_verified = False
            is_business_account = True
            profile_pic_url = "https://example.com/pic.jpg"

            @property
            def userid(self):
                raise LoginRequiredException("login required")

        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", ""])
            try:
                harness.run(RestrictedProfile())
                out = harness.flat()
                self.assertIn("[IE-2002]", out)
                self.assertIn("cannot fetch stories", out)
                self.assertNotIn("No active stories", out)
                harness.session.loader.get_stories.assert_not_called()
            finally:
                harness.close()


class OutcomeTests(unittest.TestCase):
    def _run_with_stories(self, tmp, containers, answers=None):
        harness = Harness(
            tmp, answers=answers or ["dark.ibrahim", "", ""],
        )
        harness.session.loader.get_stories.return_value = containers
        return harness

    def test_happy_path_progress_and_summary(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 3, True)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(
                tmp, [fake_container(items)],
            )
            try:
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Story item 1/2 downloaded: Photo", out)
                self.assertIn("Story item 2/2 downloaded: Video", out)
                self.assertIn("elapsed", out)
                self.assertIn("Done: 2 item(s) saved", out)
                self.assertIn("Summary: 2 downloaded, 0 skipped", out)
                self.assertIn("2 verified file(s)", out)
            finally:
                harness.close()

    def test_unknown_total_progress_says_so_far(self):
        items = [fake_item()]
        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(
                tmp, [fake_container(items, itemcount=None)],
            )
            try:
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                self.assertIn(
                    "Story item 1 so far downloaded", harness.flat(),
                )
            finally:
                harness.close()

    def test_no_stories_is_empty_not_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(tmp, [])
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("No active stories found", out)
                self.assertNotIn("Done:", out)
                self.assertNotIn("Summary:", out)
            finally:
                harness.close()

    def test_session_expired_distinct_from_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.side_effect = (
                    ConnectionException("401 Unauthorized - login")
                )
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-5003]", out)
                self.assertNotIn("No active stories", out)
                self.assertNotIn("Done:", out)
            finally:
                harness.close()

    def test_restricted_private_distinct_from_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.side_effect = (
                    PrivateProfileNotFollowedException("private")
                )
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-2003]", out)
                self.assertNotIn("No active stories", out)
            finally:
                harness.close()

    def test_checkpoint_distinct_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.side_effect = (
                    Exception("checkpoint_required by Instagram")
                )
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-5005]", out)
                self.assertNotIn("No active stories", out)
            finally:
                harness.close()

    def test_rate_limit_hard_stops(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 3)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(
                tmp, [fake_container(items)],
            )
            try:
                harness.session.loader.download_storyitem.side_effect = (
                    TooManyRequestsException("429")
                )
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-3001]", out)
                self.assertIn("Stopped early", out)
                self.assertEqual(
                    harness.session.loader.download_storyitem.call_count, 1,
                )
                self.assertIn("Failed story item(s): AAA111aaa", out)
            finally:
                harness.close()

    def test_partial_failure_summary(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 3)]
        calls = {"count": 0}

        def flaky(item, target):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("temporary glitch")
            return saver()(item, target)

        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(
                tmp, [fake_container(items)],
            )
            try:
                harness.session.loader.download_storyitem.side_effect = flaky
                harness.run()
                out = harness.flat()
                self.assertIn("Done: 1 item(s) saved", out)
                self.assertIn(
                    "Summary: 1 downloaded, 0 skipped "
                    "(already verified), 1 failed",
                    out,
                )
                self.assertIn("Failed story item(s): AAA111aaa", out)
            finally:
                harness.close()

    def test_keyboard_interrupt_summary(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 3)]
        calls = {"count": 0}

        def interrupting(item, target):
            calls["count"] += 1
            if calls["count"] == 2:
                raise KeyboardInterrupt
            return saver()(item, target)

        with tempfile.TemporaryDirectory() as tmp:
            harness = self._run_with_stories(
                tmp, [fake_container(items)],
            )
            try:
                harness.session.loader.download_storyitem.side_effect = (
                    interrupting
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Stopped early: 1 item(s) saved", out)
                self.assertIn("Summary: 1 downloaded", out)
            finally:
                harness.close()


class SkipAndCapTests(unittest.TestCase):
    def test_hash_skip_already_verified(self):
        item = fake_item()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                existing = target / f"{stem_for(item)}.jpg"
                existing.write_bytes(JPEG)
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.run()
                out = harness.flat()
                self.assertIn("skipped - already verified", out)
                self.assertIn("Summary: 0 downloaded, 1 skipped", out)
                harness.session.loader.download_storyitem.assert_not_called()
                self.assertEqual(existing.read_bytes(), JPEG)
            finally:
                harness.close()

    def test_unverified_existing_never_skips_or_succeeds(self):
        item = fake_item()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(item)}.jpg").write_bytes(b"")
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                # Library reports "already there" and writes nothing.
                harness.session.loader.download_storyitem.return_value = False
                harness.run()
                out = harness.flat()
                self.assertIn("not downloaded", out)
                self.assertIn("No story items were downloaded", out)
                self.assertNotIn("Done:", out)
                harness.session.loader.download_storyitem.assert_called_once()
            finally:
                harness.close()

    def test_safety_cap_100(self):
        item = fake_item()
        items = [item] * 101
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container(items)
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Reached the safety cap of 100", out)
                self.assertIn("Story item 100/100", out)
                self.assertNotIn("Story item 101", out)
            finally:
                harness.close()


class HighlightTests(unittest.TestCase):
    def test_highlights_scope(self):
        item = fake_item("HIGH12345", 5, is_video=True)
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "2", ""])
            try:
                harness.session.loader.get_highlights.return_value = [
                    fake_container([item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver(".mp4", MP4)
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Highlights", out)
                self.assertIn("Highlight item 1/1 downloaded: Video", out)
                self.assertIn("Done: 1 item(s) saved", out)
                harness.session.loader.get_highlights.assert_called_once_with(
                    12345
                )
                harness.session.loader.get_stories.assert_not_called()
                saved = list(harness.target("highlights").glob("*.mp4"))
                self.assertEqual(len(saved), 1)
            finally:
                harness.close()

    def test_both_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "3", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([fake_item("AAA111aaa", 2)])
                ]
                harness.session.loader.get_highlights.return_value = [
                    fake_container([fake_item("BBB222bbb", 3)])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Active stories + highlights", out)
                self.assertIn("Story item 1/1 downloaded", out)
                self.assertIn("Highlight item 1/1 downloaded", out)
                self.assertIn("Summary: 2 downloaded", out)
            finally:
                harness.close()

    def test_no_highlights_empty_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "2", ""])
            try:
                harness.session.loader.get_highlights.return_value = []
                harness.run()
                out = harness.flat()
                self.assertIn("No highlights found", out)
                self.assertNotIn("Done:", out)
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()

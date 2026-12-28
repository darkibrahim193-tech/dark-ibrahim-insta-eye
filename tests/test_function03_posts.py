# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 03 (Download Posts / Reels) handler tests.

Mocked profile/post iterators and loader only: no live Instagram.
Covers the pre-flight summary and cancel path, post-count progress
with elapsed time, SHA-256 resume-skip of already-verified files,
partial-failure summary with one user-confirmed retry round,
hard stops on rate-limit/login-required, and verified-file
counting (empty/symlink/signature-mismatch files never count).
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
from insta_eye.storage import find_post_media  # noqa: E402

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


def fake_post(shortcode="ABC123xyz", day=2, is_video=False):
    return SimpleNamespace(
        shortcode=shortcode,
        is_video=is_video,
        date_utc=datetime(2026, 1, day, 3, 4, 5, tzinfo=timezone.utc),
    )


def stem_for(post):
    return post.date_utc.strftime("%Y-%m-%d_%H-%M-%S_UTC")


def fake_profile(posts=(), **overrides):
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
    profile = SimpleNamespace(**data)
    profile.get_posts = lambda: iter(list(posts))
    return profile


class Harness:
    def __init__(self, tmp, answers=(), logged_in=False):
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
        # Real loader returns a filename string; a bare MagicMock
        # would too, so pin it to a non-string to exercise the
        # date-stem path exactly like the default pattern.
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

    def target(self):
        return self.tmp / "output" / "dark.ibrahim" / "posts"

    def close(self):
        ui.console = self.old_console

    def run(self, profile):
        with patch.object(
            self.app, "get_profile", return_value=profile
        ):
            self.app.download_posts()


def saver(files):
    """download_post side effect writing {suffix: bytes} per post."""
    def _save(post, target):
        folder = Path(target)
        for suffix, body in files.items():
            (folder / f"{stem_for(post)}{suffix}").write_bytes(body)
        return True
    return _save


class PreflightTests(unittest.TestCase):
    def test_preflight_summary_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "3", "n"])
            try:
                harness.run(fake_profile([fake_post()]))
                out = harness.flat()
                self.assertIn("Pre-flight", out)
                self.assertIn("latest 3 post(s) (max 50)", out)
                self.assertIn("Destination", out)
                self.assertIn("Not logged in", out)
                self.assertIn("Public", out)
                self.assertIn("Download cancelled", out)
                harness.session.loader.download_post.assert_not_called()
                self.assertFalse(harness.target().exists())
            finally:
                harness.close()

    def test_invalid_count_reprompts_with_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "abc", "99", "1", ""]
            )
            try:
                harness.session.loader.download_post.side_effect = saver(
                    {".jpg": JPEG}
                )
                harness.run(fake_profile([fake_post()]))
                out = harness.flat()
                self.assertEqual(out.count("[IE-1003]"), 2)
                self.assertIn("Done: 1 post(s) saved", out)
            finally:
                harness.close()

    def test_private_gate_shows_code_and_never_downloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "5"])
            try:
                harness.run(fake_profile(
                    [fake_post()], is_private=True
                ))
                out = harness.flat()
                self.assertIn("Private - login required", out)
                self.assertIn("[IE-2003]", out)
                harness.session.loader.download_post.assert_not_called()
            finally:
                harness.close()


class DownloadFlowTests(unittest.TestCase):
    def test_happy_path_progress_and_summary(self):
        posts = [fake_post("AAA111aaa", 2), fake_post("BBB222bbb", 3, True)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "2", ""])
            try:
                harness.session.loader.download_post.side_effect = saver(
                    {".jpg": JPEG}
                )
                harness.run(fake_profile(posts))
                out = harness.flat()
                self.assertIn("Post 1/2 downloaded: Photo", out)
                self.assertIn("Post 2/2 downloaded: Reel/Video", out)
                self.assertIn("elapsed", out)
                self.assertIn("Done: 2 post(s) saved", out)
                self.assertIn(
                    "Summary: 2 downloaded, 0 skipped", out
                )
                self.assertIn("2 verified file(s)", out)
            finally:
                harness.close()

    def test_hash_skip_already_verified(self):
        post = fake_post()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "1", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                existing = target / f"{stem_for(post)}.jpg"
                existing.write_bytes(JPEG)
                harness.run(fake_profile([post]))
                out = harness.flat()
                self.assertIn("skipped - already verified", out)
                self.assertIn("1 skipped (already verified)", out)
                harness.session.loader.download_post.assert_not_called()
                self.assertEqual(existing.read_bytes(), JPEG)
            finally:
                harness.close()

    def test_short_code_named_verified_file_skips(self):
        post = fake_post("XYZ789abc")
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "1", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / "XYZ789abc.mp4").write_bytes(MP4)
                harness.run(fake_profile([post]))
                self.assertIn(
                    "skipped - already verified", harness.flat()
                )
                harness.session.loader.download_post.assert_not_called()
            finally:
                harness.close()

    def test_unverified_existing_never_counts_or_skips(self):
        post = fake_post()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "1", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(post)}.jpg").write_bytes(b"")
                link = target / f"{stem_for(post)}_1.jpg"
                try:
                    link.symlink_to(target / f"{stem_for(post)}.jpg")
                except OSError:
                    link = None
                # Library reports "already there" without saving.
                harness.session.loader.download_post.return_value = False
                harness.run(fake_profile([post]))
                out = harness.flat()
                self.assertNotIn("skipped - already verified", out)
                self.assertIn("not downloaded", out)
                self.assertIn("Unverified file:", out)
                self.assertIn("empty file", out)
                if link is not None:
                    self.assertIn("symlink not followed", out)
                self.assertIn("1 failed", out)
            finally:
                harness.close()

    def test_zero_posts(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "5", ""])
            try:
                harness.run(fake_profile([]))
                self.assertIn(
                    "No posts were downloaded", harness.flat()
                )
            finally:
                harness.close()


class FailureRetryTests(unittest.TestCase):
    def test_partial_failure_retry_failed_only(self):
        posts = [fake_post("AAA111aaa", 2), fake_post("BBB222bbb", 3)]
        calls = []

        def flaky(post, target):
            calls.append(post.shortcode)
            if post.shortcode == "BBB222bbb" and calls.count(
                "BBB222bbb"
            ) == 1:
                raise RuntimeError("connection reset")
            Path(target, f"{stem_for(post)}.jpg").write_bytes(JPEG)
            return True

        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "2", "", "y"]
            )
            try:
                harness.session.loader.download_post.side_effect = flaky
                harness.run(fake_profile(posts))
                out = harness.flat()
                self.assertIn("Retry 1/1 downloaded", out)
                self.assertIn("Done: 2 post(s) saved", out)
                self.assertIn("0 failed", out)
                # Only the failed post was retried.
                self.assertEqual(
                    calls, ["AAA111aaa", "BBB222bbb", "BBB222bbb"]
                )
            finally:
                harness.close()

    def test_retry_declined_reports_failed_shortcode(self):
        post = fake_post("FAIL12345")
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "1", "", "n"]
            )
            try:
                harness.session.loader.download_post.side_effect = (
                    RuntimeError("boom")
                )
                harness.run(fake_profile([post]))
                out = harness.flat()
                self.assertIn("Failed post shortcode(s): FAIL12345", out)
                self.assertIn("1 failed", out)
                self.assertEqual(
                    harness.session.loader.download_post.call_count, 1
                )
            finally:
                harness.close()

    def test_rate_limit_hard_stop_no_retry_offer(self):
        posts = [fake_post("AAA111aaa", 2), fake_post("BBB222bbb", 3)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "2", "", "y"]
            )
            try:
                harness.session.loader.download_post.side_effect = (
                    TooManyRequestsException("429")
                )
                harness.run(fake_profile(posts))
                out = harness.flat()
                self.assertIn("[IE-3001]", out)
                self.assertIn("Stopped early: 0 post(s)", out)
                self.assertNotIn("Done:", out)
                # Second post never attempted, no retry storm.
                self.assertEqual(
                    harness.session.loader.download_post.call_count, 1
                )
            finally:
                harness.close()

    def test_login_required_hard_stop(self):
        posts = [fake_post("AAA111aaa", 2), fake_post("BBB222bbb", 3)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "2", ""])
            try:
                harness.session.loader.download_post.side_effect = (
                    LoginRequiredException("login")
                )
                harness.run(fake_profile(posts))
                out = harness.flat()
                self.assertIn("[IE-2002]", out)
                self.assertIn("Stopped early", out)
                self.assertEqual(
                    harness.session.loader.download_post.call_count, 1
                )
            finally:
                harness.close()

    def test_keyboard_interrupt_summary(self):
        posts = [fake_post("AAA111aaa", 2), fake_post("BBB222bbb", 3)]
        calls = []

        def interrupting(post, target):
            calls.append(post.shortcode)
            if len(calls) == 2:
                raise KeyboardInterrupt
            Path(target, f"{stem_for(post)}.jpg").write_bytes(JPEG)
            return True

        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["dark.ibrahim", "2", ""])
            try:
                harness.session.loader.download_post.side_effect = (
                    interrupting
                )
                harness.run(fake_profile(posts))
                out = harness.flat()
                self.assertIn("Stopped early: 1 post(s) saved", out)
                self.assertIn("Summary: 1 downloaded", out)
            finally:
                harness.close()


class StorageHelperTests(unittest.TestCase):
    def test_find_post_media_signature_and_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "2026-01-02_03-04-05_UTC.jpg").write_bytes(JPEG)
            (folder / "2026-01-02_03-04-05_UTC.txt").write_text(
                "caption", encoding="utf-8"
            )
            (folder / "2026-01-02_03-04-05_UTC_1.mp4").write_bytes(
                b"not a video"
            )
            checks = find_post_media(
                folder, stems=["2026-01-02_03-04-05_UTC"]
            )
            by_name = {c["name"]: c for c in checks}
            self.assertEqual(len(checks), 2)
            self.assertTrue(
                by_name["2026-01-02_03-04-05_UTC.jpg"]["verified"]
            )
            self.assertEqual(
                len(by_name["2026-01-02_03-04-05_UTC.jpg"]["sha256"]),
                64,
            )
            self.assertFalse(
                by_name["2026-01-02_03-04-05_UTC_1.mp4"]["verified"]
            )
            self.assertEqual(
                by_name["2026-01-02_03-04-05_UTC_1.mp4"]["reason"],
                "media signature mismatch",
            )


if __name__ == "__main__":
    unittest.main()

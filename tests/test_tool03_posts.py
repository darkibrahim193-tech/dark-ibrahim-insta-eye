# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 03 (Download Posts / Reels) independent-audit tests.

Mocked profile/post iterators and loader only: no live Instagram.
Covers defects found in the Phase 03 audit: false download success
with no/corrupt/sidecar-only output, truncated media counted as
verified, substring filename matches skipping the wrong post,
partial carousels reported complete, output-folder failures
escaping the handler, and count-prompt validation.
"""

import io
import re
import struct
import sys
import tempfile
import unittest
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.storage import (  # noqa: E402
    check_media_file,
    directory_snapshot,
    find_post_media,
    verify_new_files,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
JPEG = (
    b"\xff\xd8\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03"
    b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xfb"
    b"\xff\x00\xd2\xff\xd9"
)
JPEG_TRUNCATED = JPEG[:-2]
MP4 = (
    b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    b"\x00\x00\x00\x08moov"
    b"\x00\x00\x00\x10mdat" + b"\x00" * 8
)
MP4_TRUNCATED = MP4[:24]  # ftyp only: no moov, no mdat


def synthetic_png(complete=True):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 320, 240, 8, 2, 0, 0, 0)
    body = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    return body + chunk(b"IEND", b"") if complete else body


def fake_post(shortcode="ABC123xyz", day=2, **overrides):
    data = dict(
        shortcode=shortcode,
        is_video=False,
        date_utc=datetime(2026, 1, day, 3, 4, 5, tzinfo=timezone.utc),
    )
    data.update(overrides)
    return SimpleNamespace(**data)


def stem_for(post):
    return post.date_utc.strftime("%Y-%m-%d_%H-%M-%S_UTC")


def fake_profile(posts=()):
    profile = SimpleNamespace(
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
    profile.get_posts = lambda: iter(list(posts))
    return profile


class Harness:
    def __init__(self, tmp, answers=(), config=None):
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
        session.is_logged_in = False
        session.logged_in_as = None
        session.loader.format_filename.return_value = None
        self.session = session
        self.app = InstaEyeApp(
            config=config or Config(
                report_dir=str(self.tmp / "output"),
                session_dir=str(self.tmp),
            ),
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def flat(self):
        return " ".join(
            ANSI_RE.sub("", self.buf.getvalue()).split()
        )

    def target(self):
        return self.tmp / "output" / "dark.ibrahim" / "posts"

    def close(self):
        ui.console = self.old_console

    def run(self, profile):
        with patch.object(
            self.app, "get_profile", return_value=profile
        ):
            self.app.download_posts()


class MediaStructureTests(unittest.TestCase):
    def test_complete_media_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, body in (
                ("a.jpg", JPEG), ("b.mp4", MP4),
                ("c.png", synthetic_png()),
            ):
                (folder / name).write_bytes(body)
                check = check_media_file(folder / name)
                self.assertTrue(check["verified"], check)
                self.assertEqual(len(check["sha256"]), 64)

    def test_truncated_media_never_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, body in (
                ("a.jpg", JPEG_TRUNCATED),
                ("b.mp4", MP4_TRUNCATED),
                ("c.png", synthetic_png(complete=False)),
                ("d.mp4", MP4[:-4]),  # cut inside mdat
            ):
                (folder / name).write_bytes(body)
                check = check_media_file(folder / name)
                self.assertFalse(check["verified"], check)
                self.assertEqual(
                    check["reason"], "incomplete media file"
                )

    def test_verify_new_files_sidecar_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            before = directory_snapshot(folder)
            (folder / "post.txt").write_text(
                "caption", encoding="utf-8"
            )
            (folder / "post.jpg").write_bytes(b"<html>error</html>")
            (folder / "ok.jpg").write_bytes(JPEG)
            checks = {
                c["name"]: c
                for c in verify_new_files(folder, before)
            }
            self.assertFalse(checks["post.txt"]["verified"])
            self.assertFalse(checks["post.jpg"]["verified"])
            self.assertTrue(checks["ok.jpg"]["verified"])

    def test_token_must_be_whole_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "XABC123xyzY.jpg").write_bytes(JPEG)
            self.assertEqual(
                find_post_media(folder, tokens=["ABC123xyz"]), []
            )
            (folder / "2026_ABC123xyz.jpg").write_bytes(JPEG)
            checks = find_post_media(
                folder, tokens=["ABC123xyz"]
            )
            self.assertEqual(
                [c["name"] for c in checks],
                ["2026_ABC123xyz.jpg"],
            )

    def test_stem_sidecar_numbering_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            stem = "2026-01-02_03-04-05_UTC"
            (folder / f"{stem}_backup.jpg").write_bytes(JPEG)
            self.assertEqual(
                find_post_media(folder, stems=[stem]), []
            )
            (folder / f"{stem}_1.jpg").write_bytes(JPEG)
            (folder / f"{stem}_2.mp4").write_bytes(MP4)
            checks = find_post_media(folder, stems=[stem])
            self.assertEqual(len(checks), 2)
            self.assertTrue(all(c["verified"] for c in checks))


class DownloadOutcomeTests(unittest.TestCase):
    def run_with(self, side_effect, post=None, answers=None):
        post = post or fake_post()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp,
                answers=answers or ["dark.ibrahim", "1", "", "n"],
            )
            try:
                harness.session.loader.download_post.side_effect = (
                    side_effect
                )
                harness.run(fake_profile([post]))
                return harness.flat()
            finally:
                harness.close()

    def test_no_files_is_not_a_download(self):
        out = self.run_with(lambda post, target: True)
        self.assertIn("not downloaded", out)
        self.assertIn("1 failed", out)
        self.assertNotIn("Done:", out)

    def test_caption_only_is_not_a_download(self):
        def save_caption(post, target):
            Path(target, f"{stem_for(post)}.txt").write_text(
                "caption", encoding="utf-8"
            )
            return True

        out = self.run_with(save_caption)
        self.assertIn("not downloaded", out)
        self.assertIn("0 verified file(s)", out)
        self.assertNotIn("Unverified file:", out)

    def test_corrupt_media_is_not_a_download(self):
        def save_corrupt(post, target):
            Path(target, f"{stem_for(post)}.jpg").write_bytes(
                b"<html>error</html>"
            )
            return True

        out = self.run_with(save_corrupt)
        self.assertIn("not downloaded", out)
        self.assertIn("media signature mismatch", out)
        self.assertIn("1 failed", out)

    def test_caption_sidecar_not_counted_verified(self):
        def save_both(post, target):
            Path(target, f"{stem_for(post)}.jpg").write_bytes(JPEG)
            Path(target, f"{stem_for(post)}.txt").write_text(
                "caption", encoding="utf-8"
            )
            return True

        out = self.run_with(save_both)
        self.assertIn("Done: 1 post(s) saved", out)
        self.assertIn("1 verified file(s)", out)
        self.assertNotIn("Unverified file:", out)

    def test_partial_carousel_existing_downloads_missing(self):
        post = fake_post(mediacount=2)
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "1", ""]
            )
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(post)}_1.jpg").write_bytes(
                    JPEG
                )

                def save_second(post_, target):
                    Path(
                        target, f"{stem_for(post_)}_2.jpg"
                    ).write_bytes(JPEG)
                    return True

                harness.session.loader.download_post.side_effect = (
                    save_second
                )
                harness.run(fake_profile([post]))
                out = harness.flat()
                harness.session.loader.download_post.assert_called()
                self.assertIn("Carousel (2 media)", out)
                self.assertIn("2 verified file(s)", out)
                self.assertIn("0 failed", out)
            finally:
                harness.close()

    def test_partial_carousel_result_is_failed(self):
        post = fake_post(mediacount=3)

        def save_one(post_, target):
            Path(target, f"{stem_for(post_)}_1.jpg").write_bytes(
                JPEG
            )
            return True

        out = self.run_with(save_one, post=post)
        self.assertIn("only 1 of 3 media file(s) verified", out)
        self.assertIn("1 failed", out)
        self.assertNotIn("Done:", out)

    def test_complete_carousel_skips(self):
        post = fake_post(mediacount=2)
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "1", ""]
            )
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(post)}_1.jpg").write_bytes(
                    JPEG
                )
                (target / f"{stem_for(post)}_2.mp4").write_bytes(
                    MP4
                )
                harness.run(fake_profile([post]))
                self.assertIn(
                    "skipped - already verified", harness.flat()
                )
                harness.session.loader.download_post.\
                    assert_not_called()
            finally:
                harness.close()

    def test_output_folder_failure_is_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["dark.ibrahim", "1", ""]
            )
            try:
                blocker = Path(tmp) / "blocker"
                blocker.write_text("x", encoding="utf-8")
                harness.app.config.report_dir = str(blocker)
                harness.run(fake_profile([fake_post()]))
                self.assertIn("[IE-6006]", harness.flat())
                harness.session.loader.download_post.\
                    assert_not_called()
            finally:
                harness.close()

    def test_all_failed_wording(self):
        out = self.run_with(RuntimeError("boom"))
        self.assertIn("No posts were downloaded: 1", out)
        self.assertNotIn("may have no public posts", out)


class InputTests(unittest.TestCase):
    def test_count_rejects_underscore_and_sign(self):
        def save(post, target):
            Path(target, f"{stem_for(post)}.jpg").write_bytes(JPEG)
            return True

        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp,
                answers=["dark.ibrahim", "1_0", "+5", "1", ""],
            )
            try:
                harness.session.loader.download_post.side_effect = (
                    save
                )
                harness.run(fake_profile([fake_post()]))
                out = harness.flat()
                self.assertEqual(out.count("[IE-1003]"), 2)
                self.assertIn("Done: 1 post(s) saved", out)
            finally:
                harness.close()

    def test_config_default_clamped_to_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=tmp,
                posts_limit=999,
            )
            harness = Harness(
                tmp,
                answers=["dark.ibrahim", "", "n"],
                config=config,
            )
            try:
                harness.run(fake_profile([fake_post()]))
                self.assertIn(
                    "latest 50 post(s) (max 50)", harness.flat()
                )
            finally:
                harness.close()

    def test_format_bytes_gigabytes(self):
        self.assertEqual(
            InstaEyeApp._format_bytes(3 * 1024 ** 3), "3.0 GB"
        )
        self.assertEqual(InstaEyeApp._format_bytes(0), "0.0 KB")


if __name__ == "__main__":
    unittest.main()

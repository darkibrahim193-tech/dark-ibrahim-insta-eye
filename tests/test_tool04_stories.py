# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 04 (Download Stories) independent-audit tests.

Mocked story/highlight iterators and loader only: no live
Instagram. Covers defects found in the Phase 04 audit: a verified
file claimed by one item skipping or double-counting for another,
duplicate copies inflating verified counts, untrusted identity
values printed in the failed list, output-folder failures escaping
the handler, progress past the reported total, one section's list
failure discarding collected containers or blocking the other
section, and scope digits from non-English phone keyboards.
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

from insta_eye import storage, ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.storage import verify_new_files  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
JPEG = (
    b"\xff\xd8\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03"
    b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xfb"
    b"\xff\x00\xd2\xff\xd9"
)
MP4_TRUNCATED = (
    b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
)


class TooManyRequestsException(Exception):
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
    items = list(items)
    container = SimpleNamespace()
    if itemcount == "auto":
        container.itemcount = len(items)
    elif itemcount is not None:
        container.itemcount = itemcount
    container.get_items = lambda: iter(items)
    return container


def fake_profile():
    return SimpleNamespace(
        username="dark.ibrahim", full_name="DARK IBRAHIM",
        userid=12345, biography="", external_url="",
        followers=1000, followees=100, mediacount=25,
        is_private=False, is_verified=False,
        is_business_account=True,
        profile_pic_url="https://example.com/pic.jpg",
    )


class Harness:
    def __init__(self, tmp, answers=()):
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
        session.is_logged_in = True
        session.logged_in_as = "dark.ibrahim"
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

    def run(self):
        with patch.object(
            self.app, "get_profile", return_value=fake_profile()
        ):
            self.app.download_stories()


def saver(suffix=".jpg", body=JPEG):
    def _save(item, target):
        folder = Path(target)
        (folder / f"{stem_for(item)}{suffix}").write_bytes(body)
        return True
    return _save


class ClaimedFileTests(unittest.TestCase):
    def test_same_stem_second_item_downloads_its_own_file(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 2)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container(items)
                ]

                def save(item, target):
                    path = Path(target) / f"{stem_for(item)}.jpg"
                    if path.exists():
                        path = Path(target) / f"{stem_for(item)}_1.jpg"
                    path.write_bytes(JPEG)
                    return True

                harness.session.loader.download_storyitem.side_effect = save
                harness.run()
                out = harness.flat()
                self.assertIn("Summary: 2 downloaded, 0 skipped", out)
                self.assertIn("2 verified file(s)", out)
                self.assertEqual(
                    harness.session.loader.download_storyitem.call_count, 2
                )
            finally:
                harness.close()

    def test_same_stem_blocked_second_item_fails_honestly(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 2)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container(items)
                ]
                # Library rewrites the same filename; no new file
                # proves the second item was saved.
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Summary: 1 downloaded, 0 skipped", out)
                self.assertIn("1 failed", out)
                self.assertIn("1 verified file(s)", out)
                self.assertIn("Failed story item(s): BBB222bbb", out)
            finally:
                harness.close()

    def test_existing_copies_claimed_one_per_item(self):
        items = [fake_item("AAA111aaa", 2), fake_item("BBB222bbb", 2)]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(items[0])}.jpg").write_bytes(JPEG)
                (target / f"{stem_for(items[0])}_1.jpg").write_bytes(JPEG)
                harness.session.loader.get_stories.return_value = [
                    fake_container(items)
                ]
                harness.run()
                out = harness.flat()
                self.assertIn("Summary: 0 downloaded, 2 skipped", out)
                self.assertIn("2 verified file(s)", out)
                harness.session.loader.download_storyitem.assert_not_called()
            finally:
                harness.close()

    def test_duplicate_copies_count_once_for_one_item(self):
        item = fake_item()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                target = harness.target()
                target.mkdir(parents=True)
                (target / f"{stem_for(item)}.jpg").write_bytes(JPEG)
                (target / f"{stem_for(item)}_1.jpg").write_bytes(JPEG)
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.run()
                out = harness.flat()
                self.assertIn("Summary: 0 downloaded, 1 skipped", out)
                self.assertIn("1 verified file(s)", out)
            finally:
                harness.close()

    def test_same_item_twice_skips_without_double_count(self):
        item = fake_item()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([item, item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("duplicate item", out)
                self.assertIn("Summary: 1 downloaded, 1 skipped", out)
                self.assertIn("1 verified file(s)", out)
            finally:
                harness.close()


class IdentityAndFolderTests(unittest.TestCase):
    def test_hostile_identity_never_printed(self):
        item = fake_item("X\x1b[31mEVIL\nFAKE", 2)
        item.mediaid = "y" * 500
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    RuntimeError("boom")
                )
                harness.run()
                out = harness.output()
                self.assertIn("Failed story item(s): unknown item", out)
                self.assertNotIn("EVIL", out)
                self.assertNotIn("FAKE", out)
            finally:
                harness.close()

    def test_valid_mediaid_used_when_shortcode_invalid(self):
        item = fake_item("bad code!", 2)
        item.mediaid = 123456789
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    RuntimeError("boom")
                )
                harness.run()
                self.assertIn(
                    "Failed story item(s): 123456789", harness.flat()
                )
            finally:
                harness.close()

    def test_output_folder_failure_is_coded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                blocker = Path(tmp) / "blocker"
                blocker.write_text("x")
                harness.app.config = Config(
                    report_dir=str(blocker), session_dir=tmp
                )
                harness.run()
                self.assertIn("[IE-6006]", harness.flat())
                harness.session.loader.get_stories.assert_not_called()
            finally:
                harness.close()

    def test_scope_digit_from_other_script_keyboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "২", "n"])
            try:
                harness.run()
                out = harness.flat()
                self.assertIn("Highlights", out)
                self.assertNotIn("[IE-1003]", out)
                self.assertIn("Download cancelled", out)
            finally:
                harness.close()


class ProgressAndSectionTests(unittest.TestCase):
    def test_progress_never_passes_reported_total(self):
        items = [
            fake_item("AAA111aaa", 2),
            fake_item("BBB222bbb", 3),
            fake_item("CCC333ccc", 4),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container(items, itemcount=1)
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Story item 1/1 downloaded", out)
                self.assertIn("Story item 2 so far downloaded", out)
                self.assertNotIn("item 2/1", out)
                self.assertNotIn("item 3/1", out)
            finally:
                harness.close()

    def test_active_list_failure_still_runs_highlights(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "3", ""])
            try:
                harness.session.loader.get_stories.side_effect = (
                    RuntimeError("boom")
                )
                harness.session.loader.get_highlights.return_value = [
                    fake_container([fake_item("BBB222bbb", 3)])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                harness.session.loader.get_highlights.assert_called_once()
                self.assertIn("Highlight item 1/1 downloaded", out)
                self.assertIn("Done: 1 item(s) saved", out)
                self.assertIn("Failed story item(s): active list", out)
            finally:
                harness.close()

    def test_partial_container_list_still_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                def containers():
                    yield fake_container([fake_item("AAA111aaa", 2)])
                    raise RuntimeError("boom")

                harness.session.loader.get_stories.return_value = (
                    containers()
                )
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Story item 1 so far downloaded", out)
                self.assertIn("Done: 1 item(s) saved", out)
                self.assertIn("1 failed", out)
            finally:
                harness.close()

    def test_hard_stop_list_failure_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                def containers():
                    yield fake_container([fake_item("AAA111aaa", 2)])
                    raise TooManyRequestsException("429")

                harness.session.loader.get_stories.return_value = (
                    containers()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("[IE-3001]", out)
                self.assertIn("Stopped early", out)
                harness.session.loader.download_storyitem.assert_not_called()
            finally:
                harness.close()

    def test_items_failure_then_success_is_done_not_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                bad = fake_container([], itemcount=1)

                def broken_items():
                    raise RuntimeError("boom")
                    yield  # pragma: no cover

                bad.get_items = broken_items
                harness.session.loader.get_stories.return_value = [
                    bad,
                    fake_container([fake_item("BBB222bbb", 3)]),
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver()
                )
                harness.run()
                out = harness.flat()
                self.assertIn("Done: 1 item(s) saved", out)
                self.assertNotIn("Stopped early", out)
                self.assertIn("Failed story item(s): active list", out)
            finally:
                harness.close()


class VerifiedOutputTests(unittest.TestCase):
    def test_caption_only_download_is_not_success(self):
        item = fake_item()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver(".txt", b"caption text")
                )
                harness.run()
                out = harness.flat()
                self.assertIn("not downloaded", out)
                self.assertIn("0 verified file(s)", out)
                self.assertNotIn("Done:", out)
            finally:
                harness.close()

    def test_truncated_video_is_not_verified(self):
        item = fake_item(is_video=True)
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, ["dark.ibrahim", "", ""])
            try:
                harness.session.loader.get_stories.return_value = [
                    fake_container([item])
                ]
                harness.session.loader.download_storyitem.side_effect = (
                    saver(".mp4", MP4_TRUNCATED)
                )
                harness.run()
                out = harness.flat()
                self.assertIn("not downloaded", out)
                self.assertIn("incomplete media file", out)
                self.assertIn("0 verified file(s)", out)
            finally:
                harness.close()

    def test_verify_new_files_scan_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for index in range(5):
                (folder / f"file{index}.jpg").write_bytes(JPEG)
            with patch.object(storage, "MAX_SCAN_ENTRIES", 2):
                checks = verify_new_files(folder, {})
            self.assertEqual(len(checks), 2)
            self.assertTrue(all(c["verified"] for c in checks))


if __name__ == "__main__":
    unittest.main()

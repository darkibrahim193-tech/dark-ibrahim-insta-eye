# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 08 (Advanced Profile Intelligence) handler tests.

Mocked profiles/snapshots only: no live Instagram. Covers analyze,
full and partial compare (either side failing, hard-stop stopping
further fetching), snapshot changes with the completeness trend,
list-before-clear cancel/confirm, corrupted snapshots and
blank/invalid input codes. The similarity note must always state
that similarity does not prove the accounts share an owner.
"""

import io
import json
import re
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
from insta_eye.errors import error_info  # noqa: E402
from insta_eye.snapshots import (  # noqa: E402
    list_snapshots,
    save_snapshot,
    snapshot_completeness_trend,
    snapshot_inventory,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
NOTE_FRAGMENT = "does not prove the accounts belong to the same person"


def fake_profile(username="alice", **overrides):
    data = dict(
        username=username,
        full_name="Alice Example",
        userid=111,
        biography="Public bio https://example.com",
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


def snapshot_profile(username="alice", **overrides):
    data = {
        "username": username,
        "full_name": "Alice Example",
        "biography": "Public bio",
        "external_url": "https://example.com",
        "followers": 1000,
        "following": 100,
        "posts": 25,
        "is_private": False,
        "is_verified": False,
        "is_business_account": True,
        "profile_pic_url": "https://example.com/pic.jpg",
        "unavailable_fields": {},
    }
    data.update(overrides)
    return data


class Harness:
    def __init__(self, tmp, answers=(), width=100):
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
        # Collapse terminal wrapping so phrase assertions are stable
        # at any console width.
        text = ANSI_RE.sub("", self.buf.getvalue())
        # Drop plain/Rich table borders so wrapped phrases rejoin.
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


class IntelligenceHandlerTests(unittest.TestCase):
    def run_handler(self, tmp, answers, fetch_side_effect=None):
        harness = Harness(tmp, answers=answers)
        try:
            if fetch_side_effect is None:
                harness.app.profile_intelligence()
            else:
                with patch.object(
                    harness.app, "_fetch_profile",
                    side_effect=fetch_side_effect,
                ) as fetch:
                    harness.app.profile_intelligence()
                    harness.fetch = fetch
            return harness
        finally:
            harness.close()

    def test_analyze_happy_via_get_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["1", "alice"])
            try:
                with patch.object(
                    harness.app, "get_profile",
                    return_value=fake_profile(),
                ):
                    harness.app.profile_intelligence()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("Profile intelligence @alice", out)
            self.assertIn("Metadata completeness", out)
            self.assertIn("Report saved:", out)
            snapshots = list_snapshots(harness.app.report_dir, "alice")
            self.assertEqual(len(snapshots), 1)

    def test_compare_happy_full_verdicts_and_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["2", "alice", "bob"],
                fetch_side_effect=[
                    (fake_profile("alice"), None),
                    (fake_profile("bob", followers=2000), None),
                ],
            )
            out = harness.output()
            self.assertIn("@alice vs @bob", out)
            self.assertNotIn("PARTIAL", out)
            self.assertIn("username match", out)
            self.assertIn(NOTE_FRAGMENT, out)
            self.assertIn("Report saved:", out)

    def test_compare_second_fails_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["2", "alice", "ghost.user"],
                fetch_side_effect=[
                    (fake_profile("alice"), None),
                    (None, error_info(
                        "not_found",
                        "User not found - check the username spelling.",
                        "profile fetch",
                    )),
                ],
            )
            out = harness.output()
            self.assertIn("PARTIAL", out)
            self.assertIn("@alice", out)
            self.assertIn("available", out)
            self.assertIn("[IE-2001]", out)
            self.assertIn("not compared", out)
            self.assertIn(NOTE_FRAGMENT, out)
            reports = list(
                (Path(tmp) / "output" / "alice" / "reports").glob("*.json")
            )
            self.assertTrue(reports)
            payload = json.loads(reports[0].read_text(encoding="utf-8"))
            text = json.dumps(payload)
            self.assertIn('"partial": true', text)
            self.assertIn(NOTE_FRAGMENT, text)

    def test_compare_first_fails_partial_second_shown(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["2", "ghost.user", "bob"],
                fetch_side_effect=[
                    (None, error_info(
                        "private",
                        "This account is private.",
                        "profile fetch",
                    )),
                    (fake_profile("bob"), None),
                ],
            )
            out = harness.output()
            self.assertIn("PARTIAL", out)
            self.assertIn("[IE-2003]", out)
            self.assertIn("@bob", out)
            self.assertIn(NOTE_FRAGMENT, out)
            self.assertEqual(harness.fetch.call_count, 2)

    def test_compare_hard_stop_first_stops_fetching(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["2", "alice", "bob"],
                fetch_side_effect=[
                    (None, error_info(
                        "rate_limited",
                        "Rate limited by Instagram (429).",
                        "profile fetch",
                    )),
                ],
            )
            out = harness.output()
            self.assertIn("PARTIAL", out)
            self.assertIn("[IE-3001]", out)
            self.assertIn("Not fetched", out)
            self.assertIn(NOTE_FRAGMENT, out)
            self.assertEqual(harness.fetch.call_count, 1)

    def test_compare_both_fail_no_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["2", "ghost.one", "ghost.two"],
                fetch_side_effect=[
                    (None, error_info(
                        "not_found", "User not found.", "profile fetch")),
                    (None, error_info(
                        "not_found", "User not found.", "profile fetch")),
                ],
            )
            out = harness.output()
            self.assertIn("Neither profile could be loaded", out)
            self.assertIn(NOTE_FRAGMENT, out)
            self.assertNotIn("Report saved:", out)

    def test_snapshot_changes_with_completeness_trend(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["3", "alice"])
            try:
                save_snapshot(
                    harness.app.report_dir,
                    snapshot_profile(followers=1000),
                    timestamp="20261220T000000Z",
                )
                save_snapshot(
                    harness.app.report_dir,
                    snapshot_profile(
                        followers=1250,
                        external_url=None,
                        unavailable_fields={
                            "external_url": "login_required"
                        },
                    ),
                    timestamp="20261227T000000Z",
                )
                harness.app.profile_intelligence()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("Snapshots stored: 2", out)
            self.assertIn("followers", out)
            self.assertIn("changed: 1000 -> 1250 (+250)", out)
            self.assertIn("newly unavailable", out)
            self.assertIn("Completeness 20261220T000000Z", out)
            self.assertIn("100.0% available (11/11", out)
            self.assertIn("Completeness 20261227T000000Z", out)
            self.assertIn("90.9% available (10/11", out)

    def test_snapshot_trend_bounded_and_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(12):
                save_snapshot(
                    root, snapshot_profile(),
                    timestamp=f"202612{index + 1:02d}T000000Z",
                )
            trend = snapshot_completeness_trend(root, "alice")
            self.assertEqual(len(trend), 10)
            self.assertEqual(
                trend[0]["captured_at"], "20261203T000000Z"
            )
            folder = root / "alice" / "snapshots"
            bad = folder / "snapshot-20261228T000000Z.json"
            bad.write_text("{not json", encoding="utf-8")
            trend = snapshot_completeness_trend(root, "alice")
            self.assertFalse(trend[-1]["readable"])
            self.assertIsNone(trend[-1]["percent_available"])

    def test_clear_lists_then_cancel_keeps_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["4", "alice", ""])
            try:
                save_snapshot(
                    harness.app.report_dir, snapshot_profile(),
                    timestamp="20261220T000000Z",
                )
                save_snapshot(
                    harness.app.report_dir, snapshot_profile(),
                    timestamp="20261227T000000Z",
                )
                harness.app.profile_intelligence()
                remaining = list_snapshots(
                    harness.app.report_dir, "alice"
                )
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("Snapshots for @alice", out)
            self.assertIn("Total size", out)
            self.assertIn("snapshot-20261220T000000Z.json", out)
            self.assertIn("Snapshot history kept.", out)
            self.assertEqual(len(remaining), 2)

    def test_clear_confirm_deletes_only_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["4", "alice", "y"])
            try:
                save_snapshot(
                    harness.app.report_dir, snapshot_profile(),
                    timestamp="20261220T000000Z",
                )
                keep = (
                    harness.app.report_dir / "alice" / "keep.txt"
                )
                keep.parent.mkdir(parents=True, exist_ok=True)
                keep.write_text("keep", encoding="utf-8")
                harness.app.profile_intelligence()
                remaining = list_snapshots(
                    harness.app.report_dir, "alice"
                )
                kept = keep.exists()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("Deleted 1 snapshot(s) for @alice.", out)
            self.assertEqual(remaining, [])
            self.assertTrue(kept)

    def test_clear_corrupted_snapshot_listed_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["4", "alice", "n"])
            try:
                folder = (
                    harness.app.report_dir / "alice" / "snapshots"
                )
                folder.mkdir(parents=True)
                (folder / "snapshot-20261220T000000Z.json").write_text(
                    "{broken", encoding="utf-8"
                )
                inventory = snapshot_inventory(
                    harness.app.report_dir, "alice"
                )
                harness.app.profile_intelligence()
            finally:
                harness.close()
            self.assertEqual(inventory["count"], 1)
            self.assertFalse(inventory["entries"][0]["readable"])
            out = harness.output()
            self.assertIn("unreadable (corrupted snapshot)", out)
            self.assertIn("Snapshot history kept.", out)

    def test_snapshot_changes_corrupted_latest_no_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["3", "alice"])
            try:
                save_snapshot(
                    harness.app.report_dir, snapshot_profile(),
                    timestamp="20261220T000000Z",
                )
                folder = (
                    harness.app.report_dir / "alice" / "snapshots"
                )
                (folder / "snapshot-20261227T000000Z.json").write_text(
                    "{broken", encoding="utf-8"
                )
                harness.app.profile_intelligence()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("unreadable snapshot", out)
            self.assertIn("could not be read", out)

    def test_blank_and_invalid_inputs_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(tmp, ["9", ""])
            self.assertIn("[IE-1003]", harness.output())
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(tmp, ["2", "bad name!", ""])
            out = harness.output()
            self.assertTrue(
                "[IE-1001]" in out or "[IE-1002]" in out, out
            )
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(tmp, [""])
            self.assertIn("No choice entered.", harness.output())


if __name__ == "__main__":
    unittest.main()

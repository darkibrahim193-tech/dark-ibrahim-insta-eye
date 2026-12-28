# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 06 (Followers / Following List) independent-audit tests.

Mocked profile/list iterators only: no live Instagram, no
credentials. Covers complete JSON exports above 1000 usernames,
cap input in any digit script, bounded scanning of duplicate
floods, checkpoint timestamp/stale handling, partial export-set
cleanup, coded output-folder failures, reported-count honesty
and skipped second lists.
"""

import io
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.compare import (  # noqa: E402
    checkpoint_path,
    export_follow_list,
    load_follow_checkpoint,
    read_username_file,
    write_follow_checkpoint,
)
from insta_eye.config import Config  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def person(username):
    return SimpleNamespace(username=username)


def fake_profile(followers=(), following=(), **overrides):
    data = dict(
        username="target.user",
        full_name="Target User",
        userid=12345,
        biography="",
        external_url="",
        followers=2,
        followees=1,
        mediacount=42,
        is_private=False,
        is_verified=True,
        is_business_account=True,
        profile_pic_url="https://cdn.example.com/pic.jpg",
    )
    data.update(overrides)
    profile = SimpleNamespace(**data)
    profile.get_followers = MagicMock(
        side_effect=lambda: iter(list(followers))
    )
    profile.get_followees = MagicMock(
        side_effect=lambda: iter(list(following))
    )
    return profile


class Harness:
    def __init__(self, tmp, answers=(), follower_cap=1000):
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
        config = Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp),
            follower_cap=follower_cap,
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def flat(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = text.replace("|", " ").replace("│", " ")
        return " ".join(text.split())

    def folder(self):
        return self.tmp / "output" / "target.user"

    def run(self, profile):
        with patch.object(self.app, "get_profile", return_value=profile):
            self.app.followers_following()

    def close(self):
        ui.console = self.old_console


class ExportCompletenessTests(unittest.TestCase):
    def test_json_export_complete_above_1000(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = [f"user{i}" for i in range(1500)]
            paths = export_follow_list(
                Path(tmp), "followers", names,
                metadata={"target": "target.user", "cap": 2000},
            )
            payload = json.loads(paths[1].read_text(encoding="utf-8"))
            self.assertEqual(payload["observations"]["count"], 1500)
            self.assertEqual(
                len(payload["observations"]["usernames"]), 1500
            )
            for path in paths:
                self.assertEqual(read_username_file(path), names)

    def test_partial_export_set_cleaned_on_failure(self):
        import insta_eye.compare as compare

        with tempfile.TemporaryDirectory() as tmp:
            real = compare.atomic_write_text

            def flaky(path, text):
                if str(path).endswith(".json"):
                    raise OSError("disk full")
                return real(path, text)

            with patch.object(compare, "atomic_write_text", flaky):
                with self.assertRaises(OSError):
                    export_follow_list(
                        Path(tmp), "followers", ["alice"],
                        metadata={"target": "target.user"},
                    )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_export_metadata_sanitized(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = export_follow_list(
                Path(tmp), "followers", ["alice"],
                metadata={
                    "target": "bad name!",
                    "cap": "10",
                    "duplicates_removed": "many",
                    "resumed_count": -5,
                    "elapsed_seconds": float("nan"),
                },
            )
            raw = paths[1].read_text(encoding="utf-8")
            self.assertNotIn("NaN", raw)
            payload = json.loads(raw)
            self.assertEqual(payload["target"], "")
            self.assertIsNone(payload["observations"]["cap"])
            self.assertEqual(
                payload["observations"]["duplicates_removed"], 0
            )
            self.assertEqual(
                payload["observations"]["resumed_count"], 0
            )
            self.assertIsNone(
                payload["observations"]["elapsed_seconds"]
            )

    def test_export_capped_and_reported_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = export_follow_list(
                Path(tmp), "followers", ["alice", "bob"],
                metadata={
                    "target": "target.user", "cap": 2,
                    "capped": True, "reported_count": 1000,
                },
            )
            payload = json.loads(paths[1].read_text(encoding="utf-8"))
            self.assertTrue(payload["observations"]["capped"])
            self.assertEqual(
                payload["observations"]["reported_count"], 1000
            )
            self.assertTrue(
                any("cap" in w for w in payload["warnings"])
            )


class CapInputTests(unittest.TestCase):
    def ask(self, answers, follower_cap=1000):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=answers, follower_cap=follower_cap
            )
            try:
                return harness.app._ask_follower_cap()
            finally:
                harness.close()

    def test_other_script_digits_accepted(self):
        self.assertEqual(self.ask(["৫"]), 5)
        self.assertEqual(self.ask(["١٢"]), 12)

    def test_digit_flood_reprompts_not_crashes(self):
        self.assertEqual(self.ask(["9" * 5000, "7"]), 7)

    def test_invalid_config_default_coerced(self):
        self.assertEqual(self.ask([""], follower_cap=0), 1)
        self.assertEqual(self.ask([""], follower_cap=200000), 100000)
        self.assertEqual(self.ask([""], follower_cap="abc"), 1000)
        self.assertEqual(self.ask([""], follower_cap=True), 1000)

    def test_choice_other_script_digit(self):
        answers = iter(["১"])
        self.assertEqual(
            ui.ask_choice(["1", "2"], lambda prompt="": next(answers)),
            "1",
        )


class CollectionBoundTests(unittest.TestCase):
    def collect(self, profile, cap=10, initial=(), writer=None):
        app = InstaEyeApp.__new__(InstaEyeApp)
        return app._collect_follow_list(
            profile, "followers", cap, list(initial),
            checkpoint_writer=writer,
        )

    def test_duplicate_flood_stops_at_scan_limit(self):
        calls = [0]

        def flood():
            while True:
                calls[0] += 1
                yield person("alice")

        profile = fake_profile()
        profile.get_followers = MagicMock(side_effect=flood)
        result = self.collect(profile, cap=10)
        self.assertTrue(result["scan_limited"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["names"], ["alice"])
        self.assertEqual(result["scanned"], 1011)
        self.assertEqual(calls[0], 1011)

    def test_checkpoint_writes_scale_with_cap(self):
        writes = []
        profile = fake_profile(
            followers=[person(f"u{i}") for i in range(10000)]
        )
        result = self.collect(
            profile, cap=10000,
            writer=lambda names: writes.append(len(names)),
        )
        self.assertTrue(result["complete"])
        self.assertEqual(len(writes), 100)


class CheckpointTests(unittest.TestCase):
    def write_raw(self, folder, updated_at, usernames=("alice",)):
        path = checkpoint_path(folder, "followers")
        path.write_text(json.dumps({
            "schema_version": 1,
            "target": "target.user",
            "list": "followers",
            "cap": 10,
            "updated_at": updated_at,
            "usernames": list(usernames),
        }), encoding="utf-8")
        return path

    def test_nonsense_timestamp_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_raw(Path(tmp), "not-a-date")
            state = load_follow_checkpoint(
                path, "target.user", "followers"
            )
            self.assertEqual(state["status"], "corrupted")
            self.assertEqual(state["usernames"], [])

    def test_stale_checkpoint_flagged_not_discarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = (
                datetime.now(timezone.utc) - timedelta(days=45)
            ).isoformat()
            path = self.write_raw(Path(tmp), old)
            state = load_follow_checkpoint(
                path, "target.user", "followers"
            )
            self.assertEqual(state["status"], "valid")
            self.assertTrue(state["stale"])
            self.assertGreaterEqual(state["age_days"], 44)
            self.assertEqual(state["usernames"], ["alice"])

    def test_write_rejects_nonsense_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                write_follow_checkpoint(
                    checkpoint_path(Path(tmp), "followers"),
                    "target.user", "followers", 10, ["alice"],
                    updated_at="yesterday-ish",
                )


class HandlerTests(unittest.TestCase):
    def test_symlink_output_folder_coded_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            outside.mkdir()
            output = Path(tmp) / "output"
            output.mkdir()
            try:
                (output / "target.user").symlink_to(
                    outside, target_is_directory=True
                )
            except OSError:
                self.skipTest("symlinks unavailable")
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                harness.run(fake_profile(followers=[person("alice")]))
                self.assertIn("[IE-6006]", harness.flat())
            finally:
                harness.close()

    def test_reported_count_mismatch_warned(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                profile = fake_profile(followers=[])
                profile.followers = 1000
                harness.run(profile)
                out = harness.flat()
                self.assertIn("Reported followers: 1000", out)
                self.assertIn(
                    "profile reports 1000 followers, but 0 were "
                    "collected",
                    out,
                )
                payload = json.loads(
                    (harness.folder() / "followers.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertTrue(payload["warnings"])
            finally:
                harness.close()

    def test_second_list_skipped_summary_on_hard_stop(self):
        class TooManyRequestsException(Exception):
            pass

        def rate_limited():
            yield person("alice")
            raise TooManyRequestsException("429")

        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(following=[person("carol")])
            profile.get_followers = MagicMock(side_effect=rate_limited)
            harness = Harness(
                tmp, answers=["target.user", "3", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn(
                    "Summary: Following not fetched", out
                )
                profile.get_followees.assert_not_called()
            finally:
                harness.close()

    def test_partial_summary_honest_without_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "output" / "target.user"
            folder.mkdir(parents=True)
            real = Path(tmp) / "real.json"
            real.write_text("{}", encoding="utf-8")
            try:
                checkpoint_path(folder, "followers").symlink_to(real)
            except OSError:
                self.skipTest("symlinks unavailable")

            def interrupted():
                yield person("alice")
                raise KeyboardInterrupt

            profile = fake_profile()
            profile.get_followers = MagicMock(side_effect=interrupted)
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn(
                    "1 collected, no checkpoint saved", out
                )
                self.assertNotIn(
                    "1 collected and checkpointed", out
                )
            finally:
                harness.close()

    def test_existing_exports_bounded_and_dirs_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "followers.txt").mkdir()
            (folder / "followers_1.txt").write_text(
                "alice\n", encoding="utf-8"
            )
            (folder / "unrelated.txt").write_text(
                "x\n", encoding="utf-8"
            )
            names, total = InstaEyeApp._existing_follow_exports(
                folder, ["followers"]
            )
            self.assertEqual(names, ["followers_1.txt"])
            self.assertEqual(total, 1)


if __name__ == "__main__":
    unittest.main()

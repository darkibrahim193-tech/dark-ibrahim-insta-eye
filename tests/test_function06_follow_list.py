# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 06 (Followers / Following List) handler tests.

Mocked profile/list iterators only: no live Instagram, no
credentials. Covers the pre-flight summary and large-cap warning,
strict cap validation, local checkpoint/resume with deduplication,
corrupted-checkpoint handling, partial labelling on hard stops,
collision-safe TXT/JSON/CSV exports with the JSON report envelope,
and the retention reminder.
"""

import csv
import io
import json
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
from insta_eye.compare import (  # noqa: E402
    checkpoint_path,
    load_follow_checkpoint,
    read_username_file,
    write_follow_checkpoint,
)
from insta_eye.config import Config  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class TooManyRequestsException(Exception):
    pass


class PrivateProfileNotFollowedException(Exception):
    pass


def person(username):
    return SimpleNamespace(username=username)


def fake_profile(followers=(), following=(), **overrides):
    data = dict(
        username="target.user",
        full_name="Target User",
        userid=12345,
        biography="",
        external_url="",
        followers=1000,
        followees=100,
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
    def __init__(self, tmp, answers=(), logged_in=True, width=80):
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
        session.is_logged_in = logged_in
        session.logged_in_as = "dark.ibrahim" if logged_in else None
        self.session = session
        config = Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp),
            follower_cap=1000,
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
        text = self.output().replace("|", " ").replace("│", " ")
        return " ".join(text.split())

    def folder(self):
        return self.tmp / "output" / "target.user"

    def run(self, profile):
        with patch.object(
            self.app, "get_profile", return_value=profile
        ) as fetch:
            self.app.followers_following()
        return fetch

    def close(self):
        ui.console = self.old_console


class PreflightAndCapTests(unittest.TestCase):
    def test_preflight_large_cap_warning_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(followers=[person("alice")])
            harness = Harness(
                tmp, answers=["target.user", "1", "1001", "n"]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("Followers / Following List - Pre-flight", out)
                self.assertIn("Account @target.user", out)
                self.assertIn("List Followers", out)
                self.assertIn("Cap 1001 entries per list", out)
                self.assertIn("Destination", out)
                self.assertIn("Logged in as @dark.ibrahim", out)
                self.assertIn("Access Public", out)
                self.assertIn("Existing exports none", out)
                self.assertIn("Checkpoint followers: none", out)
                self.assertIn("Large cap: 1001 entries per list", out)
                self.assertIn("Fetch cancelled", out)
                profile.get_followers.assert_not_called()
                self.assertFalse(harness.folder().exists())
            finally:
                harness.close()

    def test_invalid_cap_reprompts_without_clamping(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(followers=[
                person("alice"), person("bob"), person("carol"),
            ])
            harness = Harness(
                tmp,
                answers=[
                    "target.user", "1", "abc", "0", "100001", "2", "",
                ],
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertEqual(out.count("[IE-1003]"), 3)
                self.assertIn("Reached the cap of 2 followers", out)
                self.assertIn("Summary: Followers 2 exported (cap 2)", out)
                saved = harness.folder() / "followers.txt"
                self.assertEqual(
                    saved.read_text(encoding="utf-8"), "alice\nbob\n"
                )
            finally:
                harness.close()

    def test_login_declined_and_invalid_username(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["target.user", "n"], logged_in=False
            )
            try:
                fetch = harness.run(fake_profile())
                out = harness.flat()
                self.assertIn("[IE-2002]", out)
                fetch.assert_not_called()
            finally:
                harness.close()
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["bad..name", ""])
            try:
                fetch = harness.run(fake_profile())
                out = harness.flat()
                self.assertIn("[IE-1001]", out)
                fetch.assert_not_called()
            finally:
                harness.close()


class ExportTests(unittest.TestCase):
    def test_happy_both_collision_safe_envelope_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "output" / "target.user"
            folder.mkdir(parents=True)
            old_followers = folder / "followers.txt"
            old_following = folder / "following.json"
            old_followers.write_text("owner old list\n", encoding="utf-8")
            old_following.write_text('{"owner": true}\n', encoding="utf-8")
            profile = fake_profile(
                followers=[
                    person("Alice"), person("alice"), person("bob"),
                    person("=cmd"), person(""),
                ],
                following=[person("carol"), person("CAROL")],
            )
            harness = Harness(
                tmp, answers=["target.user", "3", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("Existing exports 2 file(s)", out)
                self.assertIn("Summary: Followers 2 exported (cap 10)", out)
                self.assertIn("1 duplicate(s) removed", out)
                self.assertIn("2 invalid skipped", out)
                self.assertIn("Summary: Following 1 exported (cap 10)", out)
                self.assertIn("users/min", out)
                self.assertIn("Retention: exports and checkpoints", out)
                self.assertIn("Delete them when no longer needed", out)

                self.assertEqual(
                    old_followers.read_text(encoding="utf-8"),
                    "owner old list\n",
                )
                self.assertEqual(
                    old_following.read_text(encoding="utf-8"),
                    '{"owner": true}\n',
                )
                for stem, expected in (
                    ("followers_1", ["alice", "bob"]),
                    ("following_1", ["carol"]),
                ):
                    for fmt in ("txt", "json", "csv"):
                        path = folder / f"{stem}.{fmt}"
                        self.assertTrue(path.is_file(), path)
                        self.assertEqual(
                            read_username_file(path), expected
                        )
                payload = json.loads(
                    (folder / "followers_1.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(payload["schema_version"], 1)
                self.assertEqual(payload["target"], "@target.user")
                self.assertIn("authorized view", payload["source"])
                # Fake profile reports 1000 followers but the
                # iterator yielded 2: the export says so honestly.
                self.assertEqual(len(payload["warnings"]), 1)
                self.assertIn(
                    "profile reports 1000 followers",
                    payload["warnings"][0],
                )
                self.assertTrue(
                    any("stored locally only" in item
                        for item in payload["limitations"])
                )
                observations = payload["observations"]
                self.assertEqual(observations["list"], "followers")
                self.assertEqual(observations["count"], 2)
                self.assertEqual(
                    observations["usernames"], ["alice", "bob"]
                )
                self.assertFalse(observations["partial"])
                self.assertEqual(observations["duplicates_removed"], 1)
                rows = list(csv.reader(io.StringIO(
                    (folder / "followers_1.csv").read_text(
                        encoding="utf-8"
                    )
                )))
                self.assertEqual(
                    rows, [["username"], ["alice"], ["bob"]]
                )
                self.assertFalse(
                    checkpoint_path(folder, "followers").exists()
                )
                self.assertFalse(
                    checkpoint_path(folder, "following").exists()
                )
            finally:
                harness.close()


class CheckpointTests(unittest.TestCase):
    def test_interrupt_checkpoint_then_resume_merge_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            def interrupted():
                yield person("alice")
                yield person("bob")
                raise KeyboardInterrupt

            profile = fake_profile()
            profile.get_followers = MagicMock(side_effect=interrupted)
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("PARTIAL followers: 2 username(s)", out)
                self.assertIn("Summary: Followers PARTIAL", out)
                folder = harness.folder()
                self.assertFalse((folder / "followers.txt").exists())
                cp_path = checkpoint_path(folder, "followers")
                state = load_follow_checkpoint(
                    cp_path, "target.user", "followers"
                )
                self.assertEqual(state["status"], "valid")
                self.assertEqual(state["usernames"], ["alice", "bob"])
                self.assertEqual(state["cap"], 10)
                raw = cp_path.read_text(encoding="utf-8")
                self.assertNotIn("password", raw.lower())
                self.assertNotIn("session", raw.lower())
                if os.name == "posix":
                    self.assertEqual(
                        stat.S_IMODE(cp_path.stat().st_mode), 0o600
                    )
            finally:
                harness.close()

            resumed_profile = fake_profile(followers=[
                person("bob"), person("carol"), person("ALICE"),
                person("dave"),
            ])
            harness = Harness(
                tmp, answers=["target.user", "1", "10", "", ""]
            )
            try:
                harness.run(resumed_profile)
                out = harness.flat()
                self.assertIn("Checkpoint followers: 2 saved", out)
                self.assertIn("Resuming followers with 2", out)
                self.assertIn("2 duplicate(s) removed", out)
                self.assertIn("2 resumed", out)
                folder = harness.folder()
                self.assertEqual(
                    read_username_file(folder / "followers.txt"),
                    ["alice", "bob", "carol", "dave"],
                )
                self.assertFalse(
                    checkpoint_path(folder, "followers").exists()
                )
            finally:
                harness.close()

    def test_corrupted_checkpoint_ignored_exports_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "output" / "target.user"
            folder.mkdir(parents=True)
            old_export = folder / "followers.txt"
            old_export.write_text("owner export\n", encoding="utf-8")
            cp_path = checkpoint_path(folder, "followers")
            cp_path.write_text("{not json", encoding="utf-8")
            profile = fake_profile(followers=[person("alice")])
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("Checkpoint followers: corrupted - ignored", out)
                self.assertIn("existing exports are left untouched", out)
                self.assertEqual(
                    old_export.read_text(encoding="utf-8"),
                    "owner export\n",
                )
                self.assertEqual(
                    read_username_file(folder / "followers_1.txt"),
                    ["alice"],
                )
                self.assertFalse(cp_path.exists())
            finally:
                harness.close()

    def test_completed_export_clears_checkpoint_and_counts_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "output" / "target.user"
            folder.mkdir(parents=True)
            cp_path = checkpoint_path(folder, "followers")
            cp_path.write_text(json.dumps({
                "schema_version": 1,
                "target": "target.user",
                "list": "followers",
                "cap": 10,
                "updated_at": "2026-12-27T00:00:00+00:00",
                "usernames": ["Alice", "alice", "bob"],
            }), encoding="utf-8")
            profile = fake_profile(followers=[
                person("bob"), person("carol"),
            ])
            harness = Harness(
                tmp, answers=["target.user", "1", "10", "", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("2 duplicate(s) removed", out)
                self.assertIn("2 resumed", out)
                self.assertEqual(
                    read_username_file(folder / "followers.txt"),
                    ["alice", "bob", "carol"],
                )
                self.assertFalse(cp_path.exists())
            finally:
                harness.close()

    def test_checkpoint_mismatch_and_symlink_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cp_path = checkpoint_path(folder, "followers")
            write_follow_checkpoint(
                cp_path, "other.user", "followers", 10, ["alice"]
            )
            state = load_follow_checkpoint(
                cp_path, "target.user", "followers"
            )
            self.assertEqual(state["status"], "mismatch")
            self.assertEqual(state["usernames"], [])

            target = folder / "real-checkpoint.json"
            target.write_text("{}", encoding="utf-8")
            link = checkpoint_path(folder, "following")
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("symlinks unavailable")
            state = load_follow_checkpoint(
                link, "target.user", "following"
            )
            self.assertEqual(state["status"], "symlink")
            self.assertEqual(target.read_text(encoding="utf-8"), "{}")


class HardStopTests(unittest.TestCase):
    def test_rate_limit_partial_checkpoint_and_second_list_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            def rate_limited():
                yield person("alice")
                raise TooManyRequestsException("429")

            profile = fake_profile(following=[person("carol")])
            profile.get_followers = MagicMock(side_effect=rate_limited)
            harness = Harness(
                tmp, answers=["target.user", "3", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn("[IE-3001]", out)
                self.assertIn("PARTIAL followers: 1 username(s)", out)
                self.assertIn("Summary: Followers PARTIAL", out)
                self.assertIn("Retention: exports and checkpoints", out)
                profile.get_followees.assert_not_called()
                folder = harness.folder()
                self.assertFalse((folder / "followers.txt").exists())
                state = load_follow_checkpoint(
                    checkpoint_path(folder, "followers"),
                    "target.user",
                    "followers",
                )
                self.assertEqual(state["usernames"], ["alice"])
            finally:
                harness.close()

    def test_private_gate_partial_with_stable_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(is_private=True)
            profile.get_followers = MagicMock(
                side_effect=PrivateProfileNotFollowedException("private")
            )
            harness = Harness(
                tmp, answers=["target.user", "1", "10", ""]
            )
            try:
                harness.run(profile)
                out = harness.flat()
                self.assertIn(
                    "Access Private - logged in "
                    "(account must follow it)",
                    out,
                )
                self.assertIn("[IE-2003]", out)
                self.assertIn("PARTIAL followers: 0 username(s)", out)
                state = load_follow_checkpoint(
                    checkpoint_path(harness.folder(), "followers"),
                    "target.user",
                    "followers",
                )
                self.assertEqual(state["status"], "valid")
                self.assertEqual(state["usernames"], [])
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()

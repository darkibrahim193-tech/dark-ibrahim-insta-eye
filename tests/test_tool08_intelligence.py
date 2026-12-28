# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 08 (Advanced Profile Intelligence) independent-audit tests.

Mocked profiles/snapshots only: no live Instagram. Covers the
evidenced defect groups from the Tool 08 audit: unavailable fields
invented as zero/False, huge-count overflow, same-account compare,
silent text/link truncation, snapshot timestamp traversal and
hostile records, symlink/NaN/wrong-username snapshots, storage
failures discarding collected analysis, and inventory totals.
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
from insta_eye.analysis import (  # noqa: E402
    analyze_links,
    compare_text,
    consistency_warnings,
    metadata_completeness,
    normalize_url,
)
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.profile import analyze_profile, compare_profiles  # noqa: E402
from insta_eye.snapshots import (  # noqa: E402
    classify_snapshot_diff,
    latest_diff,
    list_snapshots,
    load_snapshot,
    prune_snapshots,
    save_snapshot,
    snapshot_completeness_trend,
    snapshot_inventory,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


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
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


class AnalysisHonestyTests(unittest.TestCase):
    def test_unavailable_followers_give_no_ratio(self):
        analysis = analyze_profile({
            "username": "alice", "followers": None, "following": 10,
            "unavailable_fields": {"followers": "login_required"},
        })
        self.assertIsNone(analysis["follower_following_ratio"])

    def test_unavailable_flags_are_unknown_not_false(self):
        analysis = analyze_profile({
            "username": "alice",
            "unavailable_fields": {
                "is_private": "private",
                "is_verified": "private",
                "is_business_account": "private",
            },
        })
        self.assertEqual(analysis["account_type"], "unknown")
        self.assertIsNone(analysis["verified"])
        self.assertIsNone(analysis["business"])

    def test_huge_counts_do_not_overflow(self):
        analysis = analyze_profile({
            "username": "alice", "followers": 10 ** 400, "following": 1,
        })
        self.assertIsNone(analysis["profile"]["followers"])
        self.assertIsNone(analysis["follower_following_ratio"])
        warnings = consistency_warnings(
            {"followers": 10 ** 400, "following": 1}
        )
        self.assertIn("ratio_high", [w["code"] for w in warnings])
        self.assertLess(len(warnings[0]["observation"]), 80)

    def test_compare_unavailable_side_is_none_with_reason(self):
        result = compare_profiles(
            {"username": "alice", "is_private": None, "followers": None,
             "unavailable_fields": {
                 "is_private": "private", "followers": "private"}},
            {"username": "bob", "is_private": False, "followers": 5},
        )
        self.assertIsNone(result["comparison"]["is_private"]["first"])
        self.assertIsNone(result["comparison"]["followers"]["first"])
        self.assertEqual(
            result["unavailable_fields"]["first"]["is_private"],
            "private",
        )
        self.assertNotIn("followers", result["deltas_second_minus_first"])
        self.assertFalse(result["same_account"])

    def test_compare_same_account_detected_by_userid(self):
        result = compare_profiles(
            {"username": "alice", "userid": 42},
            {"username": "alice_new", "userid": 42},
        )
        self.assertTrue(result["same_account"])

    def test_compare_text_difference_past_bound_is_not_exact(self):
        verdict = compare_text("x" * 6000 + "A", "x" * 6000 + "B")
        self.assertNotEqual(verdict["status"], "exact")
        self.assertTrue(verdict["truncated"])
        exact = compare_text("x" * 6000, "x" * 6000)
        self.assertEqual(exact["status"], "exact")
        self.assertFalse(exact["truncated"])

    def test_analyze_links_truncation_is_reported(self):
        summary = analyze_links(
            f"https://example{i}.com/" for i in range(600)
        )
        self.assertEqual(summary["total"], 500)
        self.assertTrue(summary["truncated"])
        small = analyze_links(["https://example.com/"])
        self.assertFalse(small["truncated"])

    def test_normalize_url_idn_and_ipv6(self):
        idn = normalize_url("https://münchen.de/path")
        self.assertTrue(idn["valid"])
        self.assertEqual(idn["domain"], "xn--mnchen-3ya.de")
        ipv6 = normalize_url("https://[2001:db8::1]:8443/x")
        self.assertTrue(ipv6["valid"])
        self.assertEqual(
            ipv6["normalized"], "https://[2001:db8::1]:8443/x"
        )

    def test_metadata_completeness_malformed_entry(self):
        result = metadata_completeness(
            {"a": "available", "b": {"availability": "available"}}
        )
        self.assertEqual(result["available"], 1)
        self.assertEqual(result["unavailable"], 1)


class SnapshotSafetyTests(unittest.TestCase):
    def test_timestamp_traversal_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "reports"
            base.mkdir()
            with self.assertRaises(ValueError):
                save_snapshot(
                    base, snapshot_profile(),
                    timestamp="/../../../../evil",
                )
            self.assertEqual(list(Path(tmp).rglob("evil*.json")), [])

    def test_hostile_record_is_bounded_and_typed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = save_snapshot(base, {
                "username": "alice",
                "biography": "x" * 6_000_000,
                "followers": "lots",
                "is_private": "maybe",
                "unavailable_fields": {
                    "followers": "login_required",
                    "\x1b[31mEVIL": "y" * 100000,
                },
            })
            self.assertLess(path.stat().st_size, 100_000)
            record = load_snapshot(path)
            self.assertEqual(len(record["profile"]["biography"]), 10000)
            self.assertIsNone(record["profile"]["followers"])
            self.assertIsNone(record["profile"]["is_private"])
            self.assertEqual(
                record["unavailable_fields"],
                {"followers": "login_required"},
            )

    def test_retention_clamped_and_bool_is_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for index in range(3):
                save_snapshot(
                    base, snapshot_profile(followers=index),
                    retention=10 ** 9,
                    timestamp=f"2026010{index + 1}T000000Z",
                )
            folder = base / "alice" / "snapshots"
            self.assertEqual(prune_snapshots(folder, True), 0)
            self.assertEqual(len(list_snapshots(base, "alice")), 3)

    def test_load_snapshot_symlink_and_nan_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            secret = base / "secret.json"
            secret.write_text(
                json.dumps({"profile": {"username": "mallory"}}),
                encoding="utf-8",
            )
            link = base / "snapshot-link.json"
            link.symlink_to(secret)
            with self.assertRaises(ValueError):
                load_snapshot(link)
            nan = base / "snapshot-nan.json"
            nan.write_text(
                '{"captured_at": "20260101T000000Z", "profile": '
                '{"username": "alice", "followers": NaN}, '
                '"unavailable_fields": {}}',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_snapshot(nan)

    def test_wrong_username_snapshot_never_diffed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            save_snapshot(
                base, snapshot_profile(followers=1000),
                timestamp="20260101T000000Z",
            )
            save_snapshot(
                base, snapshot_profile(followers=1100),
                timestamp="20260102T000000Z",
            )
            folder = base / "alice" / "snapshots"
            (folder / "snapshot-20260103T000000Z.json").write_text(
                json.dumps({
                    "captured_at": "20260103T000000Z",
                    "profile": {"username": "bob", "followers": 999},
                    "unavailable_fields": {},
                }),
                encoding="utf-8",
            )
            diff = latest_diff(base, "alice")
            self.assertIsNotNone(diff)
            self.assertEqual(diff["skipped_unreadable"], 1)
            self.assertEqual(
                diff["changes"]["followers"]["delta"], 100
            )
            trend = snapshot_completeness_trend(base, "alice")
            self.assertFalse(trend[-1]["readable"])
            inventory = snapshot_inventory(base, "alice")
            self.assertIn("different username", inventory["entries"][-1]["note"])

    def test_corrupt_latest_skipped_for_readable_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            save_snapshot(
                base, snapshot_profile(followers=1000),
                timestamp="20260101T000000Z",
            )
            save_snapshot(
                base, snapshot_profile(followers=1200),
                timestamp="20260102T000000Z",
            )
            folder = base / "alice" / "snapshots"
            (folder / "snapshot-20260103T000000Z.json").write_text(
                "{broken", encoding="utf-8"
            )
            diff = latest_diff(base, "alice")
            self.assertEqual(diff["skipped_unreadable"], 1)
            self.assertEqual(diff["to"], "20260102T000000Z")

    def test_inventory_total_covers_unlisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            folder = base / "alice" / "snapshots"
            folder.mkdir(parents=True)
            total = 0
            for index in range(505):
                content = json.dumps({
                    "captured_at": "20260101T000000Z",
                    "profile": {"username": "alice"},
                    "unavailable_fields": {},
                })
                path = folder / f"snapshot-20260101T{index:06d}Z.json"
                path.write_text(content, encoding="utf-8")
                total += len(content.encode("utf-8"))
            inventory = snapshot_inventory(base, "alice")
            self.assertEqual(inventory["count"], 505)
            self.assertEqual(inventory["listed"], 500)
            self.assertTrue(inventory["truncated"])
            self.assertEqual(inventory["total_bytes"], total)
            # Listed entries are the newest ones.
            self.assertIn("000504", inventory["entries"][-1]["filename"])

    def test_classify_nan_is_missing_evidence(self):
        entry = classify_snapshot_diff(
            {"followers": float("nan")}, {"followers": float("nan")}
        )["followers"]
        self.assertEqual(entry["status"], "missing_evidence")
        self.assertNotIn("delta", entry)


class HandlerTests(unittest.TestCase):
    def test_same_username_compare_fetches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["2", "alice", "ALICE"])
            try:
                with patch.object(
                    harness.app, "_fetch_profile"
                ) as fetch:
                    harness.app.profile_intelligence()
            finally:
                harness.close()
            fetch.assert_not_called()
            self.assertIn("same account", harness.output())

    def test_compare_shows_unavailable_and_delta(self):
        class Restricted:
            pass

        profile = Restricted()
        for key, value in vars(fake_profile("alice")).items():
            setattr(profile, key, value)

        def raise_login(self):
            raise RuntimeError("Please login")

        Restricted.is_private = property(raise_login)
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["2", "alice", "bob"])
            try:
                with patch.object(
                    harness.app, "_fetch_profile",
                    side_effect=[
                        (profile, None),
                        (fake_profile("bob", followers=1500, userid=222), None),
                    ],
                ):
                    harness.app.profile_intelligence()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("unavailable (unavailable)", out)
            self.assertIn("followers delta +500", out)
            self.assertIn("+50.0%", out)

    def test_analyze_storage_failure_keeps_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["1", "alice"])
            try:
                blocked = Path(tmp) / "output" / "alice"
                blocked.mkdir(parents=True)
                (blocked / "snapshots").write_text(
                    "x", encoding="utf-8"
                )
                with patch.object(
                    harness.app, "get_profile",
                    return_value=fake_profile(),
                ):
                    harness.app.profile_intelligence()
            finally:
                harness.close()
            out = harness.output()
            self.assertIn("Profile intelligence @alice", out)
            self.assertIn("[IE-6006]", out)

    def test_snapshot_changes_symlinked_folder_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["3", "alice"])
            try:
                outside = Path(tmp) / "outside"
                outside.mkdir()
                folder = Path(tmp) / "output" / "alice"
                folder.mkdir(parents=True)
                (folder / "snapshots").symlink_to(
                    outside, target_is_directory=True
                )
                harness.app.profile_intelligence()
            finally:
                harness.close()
            self.assertIn("[IE-6006]", harness.output())

    def test_clear_history_yes_confirms(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["4", "alice", "yes"])
            try:
                save_snapshot(
                    harness.app.report_dir, snapshot_profile()
                )
                harness.app.profile_intelligence()
                remaining = list_snapshots(
                    harness.app.report_dir, "alice"
                )
            finally:
                harness.close()
            self.assertEqual(remaining, [])
            self.assertIn("Deleted 1 snapshot(s)", harness.output())


if __name__ == "__main__":
    unittest.main()

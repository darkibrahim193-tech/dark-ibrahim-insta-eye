# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Report generation, history search and snapshot diff tests."""

import json
import tempfile
import unittest
from pathlib import Path

from insta_eye.reports import (
    generate_report,
    list_reports,
    render_csv,
    render_html,
    render_json,
    render_txt,
    search_reports,
)
from insta_eye.snapshots import (
    diff_profiles,
    latest_diff,
    list_snapshots,
    save_snapshot,
)
from insta_eye.storage import atomic_write_text, dedupe_preserving_order

PROFILE = {
    "username": "dark.ibrahim",
    "full_name": "DARK IBRAHIM",
    "biography": "Cyber Security Expert",
    "external_url": "https://example.com",
    "followers": 1000,
    "following": 100,
    "posts": 25,
    "is_private": False,
    "is_verified": False,
    "is_business_account": True,
    "profile_pic_url": "https://example.com/pic.jpg",
}


class ReportRenderTests(unittest.TestCase):
    DATA = {"username": "dark.ibrahim", "bio": "<script>alert(1)</script>",
            "followers": 1000, "tags": ["a", "b"]}

    def test_txt_json_csv(self):
        self.assertIn("dark.ibrahim", render_txt("Profile", self.DATA))
        payload = json.loads(render_json("Profile", self.DATA))
        self.assertEqual(payload["data"]["followers"], 1000)
        self.assertEqual(payload["tool"], "DARK IBRAHIM INSTA EYE")
        self.assertIn("field,value", render_csv("Profile", self.DATA))

    def test_html_escapes_values(self):
        page = render_html("Profile", self.DATA)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("DARK IBRAHIM INSTA EYE", page)

    def test_generate_and_search_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(
                Path(tmp), "dark.ibrahim", "profile-intelligence",
                {"followers": 1000, "note": "needleword"},
                formats=("txt", "json", "csv", "html"),
                timestamp="20261212T120000Z",
            )
            self.assertEqual(len(paths), 4)
            self.assertTrue(all(p.is_file() for p in paths))
            self.assertTrue(all("20261212T120000Z" in p.name for p in paths))
            self.assertEqual(len(list_reports(Path(tmp))), 4)
            self.assertTrue(search_reports(Path(tmp), "needleword"))
            self.assertTrue(search_reports(Path(tmp), "profile-intelligence"))
            self.assertEqual(search_reports(Path(tmp), "absent-word"), [])


class SnapshotTests(unittest.TestCase):
    def test_save_list_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_snapshot(Path(tmp), PROFILE, timestamp="20261201T000000Z")
            updated = dict(PROFILE, followers=1250, biography="New bio")
            save_snapshot(Path(tmp), updated, timestamp="20261212T000000Z")
            self.assertEqual(len(list_snapshots(Path(tmp), "dark.ibrahim")), 2)
            diff = latest_diff(Path(tmp), "dark.ibrahim")
            self.assertIsNotNone(diff)
            self.assertEqual(diff["changes"]["followers"]["delta"], 250)
            self.assertEqual(diff["changes"]["biography"]["after"], "New bio")
            self.assertNotIn("posts", diff["changes"])

    def test_retention_prunes_old_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            for day in range(1, 6):
                save_snapshot(
                    Path(tmp), PROFILE, retention=3,
                    timestamp=f"2026120{day}T000000Z",
                )
            self.assertEqual(len(list_snapshots(Path(tmp), "dark.ibrahim")), 3)

    def test_diff_profiles_no_changes(self):
        self.assertEqual(diff_profiles(PROFILE, dict(PROFILE)), {})

    def test_latest_diff_needs_two_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(latest_diff(Path(tmp), "nobody.here"))


class StorageTests(unittest.TestCase):
    def test_atomic_write_replaces_and_keeps_no_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "file.txt"
            atomic_write_text(path, "first")
            atomic_write_text(path, "second")
            self.assertEqual(path.read_text(encoding="utf-8"), "second")
            leftovers = [p for p in path.parent.iterdir() if p.suffix == ".tmp"]
            self.assertEqual(leftovers, [])

    def test_dedupe_preserving_order(self):
        self.assertEqual(
            dedupe_preserving_order(["Bob", "alice", "bob", "Alice"]),
            ["Bob", "alice"],
        )


if __name__ == "__main__":
    unittest.main()

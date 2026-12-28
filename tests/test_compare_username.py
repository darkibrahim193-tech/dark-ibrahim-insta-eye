# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Follow-list intelligence and username intelligence tests."""

import json
import tempfile
import unittest
from pathlib import Path

from insta_eye.compare import (
    compare_follow_lists,
    duplicate_report,
    export_usernames,
    read_username_file,
)
from insta_eye.username_intel import (
    compare_usernames,
    levenshtein,
    similar_usernames,
    similarity_ratio,
)


class FollowCompareTests(unittest.TestCase):
    def test_mutual_non_followers_fans(self):
        result = compare_follow_lists(
            followers=["alice", "bob", "carol"],
            following=["bob", "carol", "dave"],
        )
        self.assertEqual(result["mutual"], ["bob", "carol"])
        self.assertEqual(result["non_followers"], ["dave"])
        self.assertEqual(result["fans"], ["alice"])
        self.assertEqual(result["followers_count"], 3)

    def test_case_insensitive_and_invalid_dropped(self):
        result = compare_follow_lists(["Alice", "ALICE", "../bad"], ["alice"])
        self.assertEqual(result["mutual"], ["alice"])
        self.assertEqual(result["followers_count"], 1)

    def test_duplicate_report(self):
        report = duplicate_report(["alice", "bob", "Alice", "alice", "carol"])
        self.assertEqual(report["total_entries"], 5)
        self.assertEqual(report["unique_entries"], 3)
        self.assertEqual(report["duplicate_entries"], 2)
        self.assertEqual(report["duplicates"], {"alice": 3})


class UsernameFileTests(unittest.TestCase):
    def test_read_txt_csv_json_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "a.txt").write_text("@alice\nbob\n\nalice\n", encoding="utf-8")
            self.assertEqual(read_username_file(base / "a.txt"), ["alice", "bob"])

            (base / "b.csv").write_text("username\ncarol\ndave\n", encoding="utf-8")
            self.assertEqual(read_username_file(base / "b.csv"), ["carol", "dave"])

            (base / "c.json").write_text(
                json.dumps({"usernames": ["erin", "frank"]}), encoding="utf-8"
            )
            self.assertEqual(read_username_file(base / "c.json"), ["erin", "frank"])

            for fmt in ("txt", "json", "csv"):
                path = export_usernames(base / f"out.{fmt}", ["alice", "bob"], fmt)
                self.assertTrue(path.is_file())
                self.assertEqual(read_username_file(path), ["alice", "bob"])


class UsernameIntelTests(unittest.TestCase):
    def test_levenshtein(self):
        self.assertEqual(levenshtein("kitten", "sitting"), 3)
        self.assertEqual(levenshtein("same", "same"), 0)
        self.assertEqual(levenshtein("", "abc"), 3)
        self.assertEqual(levenshtein("abc", ""), 3)

    def test_similarity_ratio(self):
        self.assertEqual(similarity_ratio("dark", "dark"), 1.0)
        self.assertGreater(similarity_ratio("darkibrahim", "dark.ibrahim"), 0.8)
        self.assertLess(similarity_ratio("alice", "zzzzz"), 0.5)

    def test_compare_usernames(self):
        result = compare_usernames("@dark.ibrahim", "dark_ibrahim")
        self.assertTrue(result["first_valid"])
        self.assertEqual(result["edit_distance"], 1)
        self.assertEqual(result["common_prefix"], "dark")
        self.assertEqual(result["common_suffix"], "ibrahim")

    def test_similar_usernames_ranked(self):
        dataset = ["dark.ibrahim", "darkibrahim2", "alice", "dark_ibrahim", "bob"]
        matches = similar_usernames("darkibrahim", dataset, limit=3)
        names = [m["username"] for m in matches]
        self.assertNotIn("alice", names)
        self.assertTrue(names)
        self.assertGreaterEqual(matches[0]["similarity"], matches[-1]["similarity"])


if __name__ == "__main__":
    unittest.main()

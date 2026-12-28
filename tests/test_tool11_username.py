# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 11 (Username Intelligence) independent-audit tests.

Local inputs only: no network, no availability checking. Covers
one consistent similarity definition between compare and dataset
search, bounded overlong inputs, reference normalization (profile
URL target, ``@@name``), threshold parsing (percent, comma decimal,
any-script digits, rejected notation), dataset type confusion,
exact match totals behind the top-20 cap, quoted dataset paths,
empty/target-only datasets, and exact threshold display.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_function11_username import run_module  # noqa: E402

from insta_eye.username_intel import (  # noqa: E402
    compare_usernames,
    normalize_threshold,
    parse_similarity_threshold,
    similar_usernames,
    similar_usernames_detailed,
    similarity_ratio,
)


class SimilarityConsistencyTests(unittest.TestCase):
    def test_compare_and_search_agree_on_transposition(self):
        compared = compare_usernames("alice", "alcie")
        searched = similar_usernames(
            "alice", ["alcie"], min_similarity=0
        )
        self.assertEqual(compared["similarity"], 0.8)
        self.assertEqual(
            searched[0]["similarity"], compared["similarity"]
        )
        self.assertEqual(searched[0]["edit_distance"], 2)

    def test_overlong_input_never_looks_near_identical(self):
        self.assertLess(similarity_ratio("a" * 100_000, "alice"), 0.1)
        result = compare_usernames("a" * 100_000, "b" * 100_000)
        self.assertEqual(result["similarity"], 0.0)
        self.assertLessEqual(len(result["first"]), 200)

    def test_identical_flag_case_insensitive(self):
        result = compare_usernames("Alice", "ALICE")
        self.assertTrue(result["identical"])
        self.assertEqual(result["similarity"], 1.0)
        self.assertFalse(compare_usernames("alice", "alices")["identical"])


class ReferenceNormalizationTests(unittest.TestCase):
    def test_profile_url_target_excludes_itself(self):
        matches = similar_usernames(
            "https://www.instagram.com/alice/",
            ["alice", "alices"],
            min_similarity=0,
        )
        self.assertEqual(
            [m["username"] for m in matches], ["alices"]
        )

    def test_double_at_is_not_valid(self):
        result = compare_usernames("@@alice", "alice")
        self.assertFalse(result["first_valid"])
        self.assertTrue(result["first_issues"])

    def test_compare_accepts_profile_url(self):
        result = compare_usernames(
            "https://www.instagram.com/alice/", "@alice"
        )
        self.assertTrue(result["first_valid"])
        self.assertTrue(result["identical"])

    def test_invalid_target_matches_nothing(self):
        self.assertEqual(
            similar_usernames("bad!name", ["badname"], min_similarity=0),
            [],
        )
        self.assertEqual(
            similar_usernames("", ["a"], min_similarity=0), []
        )


class ThresholdParsingTests(unittest.TestCase):
    def test_percent_comma_and_any_script_digits(self):
        self.assertEqual(parse_similarity_threshold("80%"), 0.8)
        self.assertEqual(parse_similarity_threshold("0,80"), 0.8)
        self.assertEqual(parse_similarity_threshold("০.৮০"), 0.8)
        self.assertEqual(parse_similarity_threshold("৮০%"), 0.8)
        self.assertEqual(parse_similarity_threshold(".8"), 0.8)
        self.assertEqual(parse_similarity_threshold("1"), 1.0)
        self.assertEqual(parse_similarity_threshold("100%"), 1.0)

    def test_ambiguous_notation_rejected(self):
        for raw in ("80", "8e-1", "0_8", "nan", "inf", "-0.5",
                    "101%", "1.5", "", "abc"):
            self.assertIsNone(
                parse_similarity_threshold(raw), raw
            )

    def test_normalize_threshold_string_forms(self):
        self.assertEqual(normalize_threshold("80%"), 0.8)
        self.assertEqual(normalize_threshold("0,80"), 0.8)
        self.assertEqual(normalize_threshold(True), 0.5)
        self.assertEqual(normalize_threshold(2), 1.0)


class DatasetGuardTests(unittest.TestCase):
    def test_string_dataset_is_not_iterated_by_character(self):
        self.assertEqual(
            similar_usernames("alice", "alices", min_similarity=0),
            [],
        )

    def test_non_string_rows_never_become_usernames(self):
        matches = similar_usernames(
            "alice",
            [True, None, 123, 1.5, ["alices"], "alices"],
            min_similarity=0,
        )
        self.assertEqual(
            [m["username"] for m in matches], ["alices"]
        )

    def test_none_dataset_and_zero_limit(self):
        self.assertEqual(similar_usernames("alice", None), [])
        matches, total = similar_usernames_detailed(
            "alice", ["alices", "alice2"], limit=0, min_similarity=0
        )
        self.assertEqual(matches, [])
        self.assertEqual(total, 2)

    def test_exact_total_behind_cap(self):
        matches, total = similar_usernames_detailed(
            "alice",
            [f"alice{i}" for i in range(30)],
            limit=20,
            min_similarity=0.5,
        )
        self.assertEqual(len(matches), 20)
        self.assertEqual(total, 30)


class ModuleFlowTests(unittest.TestCase):
    def _dataset(self, tmp, text, name="dataset.txt"):
        path = Path(tmp) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_showing_of_total_and_quoted_path_and_percent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._dataset(
                tmp, "\n".join(f"alice{i}" for i in range(30))
            )
            output = run_module(
                tmp, ["2", "alice", f'"{path}"', "80%"]
            )
            self.assertIn("Minimum similarity 0.80", output)
            self.assertIn("showing 20 of 30 match(es)", output)

    def test_empty_and_target_only_dataset_skip_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = self._dataset(tmp, "\n\n", "empty.txt")
            output = run_module(tmp, ["2", "alice", str(empty)])
            self.assertIn(
                "no valid usernames to search", output
            )
            only = self._dataset(tmp, "alice\n", "only.txt")
            output = run_module(tmp, ["2", "alice", str(only)])
            self.assertIn(
                "only the target username itself", output
            )

    def test_threshold_displayed_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._dataset(tmp, "alices\n")
            output = run_module(
                tmp, ["2", "alice", str(path), "0.9999"]
            )
            self.assertIn("similarity 0.9999 or above", output)
            self.assertNotIn("similarity 1.00 or above", output)

    def test_lookalike_letter_note_and_identical_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, ["1", "аlice"])  # Cyrillic a
            self.assertIn("look-alike", output)
            output = run_module(tmp, ["3", "alice", "ALICE"])
            self.assertIn("same username text", output)


if __name__ == "__main__":
    unittest.main()

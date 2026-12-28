# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 1 gap-audit regressions (mocked, no network).

Each test reproduces a defect found by probing edge cases previous
rounds had not covered: non-finite config numbers, control-character
paths, corrupted snapshots, malformed list files, broken dependency
metadata, hostile profile field values and non-binary downloads.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from insta_eye.compare import read_username_file
from insta_eye.config import Config, load_config
from insta_eye.dependencies import check_dependency
from insta_eye.extract import analyze_bio, extract_contacts
from insta_eye.profile import download_image, profile_to_dict
from insta_eye.snapshots import latest_diff, prune_snapshots, save_snapshot
from insta_eye.username_intel import compare_usernames, similar_usernames
from insta_eye.validation import validate_username


class ConfigGapTests(unittest.TestCase):
    def _load(self, content: str) -> Config:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(content, encoding="utf-8")
            return load_config(path)

    def test_infinity_values_do_not_crash_startup(self) -> None:
        for content in (
            '{"follower_cap": Infinity}',
            '{"posts_limit": -Infinity}',
            '{"follower_cap": "inf"}',
            '{"follower_cap": 1e999}',
        ):
            cfg = self._load(content)
            self.assertEqual(cfg.validate(), [])

    def test_control_character_paths_fall_back_to_defaults(self) -> None:
        cfg = self._load('{"report_dir": "out\\u0000x", "session_dir": "a\\nb"}')
        self.assertEqual(cfg.report_dir, "output")
        self.assertEqual(cfg.session_dir, ".")


class SnapshotGapTests(unittest.TestCase):
    def test_corrupted_snapshot_diff_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            save_snapshot(
                base, {"username": "abc", "followers": 1},
                timestamp="20260101T000000Z",
            )
            folder = base / "abc" / "snapshots"
            (folder / "snapshot-20260102T000000Z.json").write_text(
                "{corrupt", encoding="utf-8"
            )
            self.assertIsNone(latest_diff(base, "abc"))

    def test_prune_with_infinite_retention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(prune_snapshots(Path(tmp), float("inf")), 0)  # type: ignore[arg-type]


class ListFileGapTests(unittest.TestCase):
    def test_directory_and_bad_csv_raise_clear_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(ValueError):
                read_username_file(base)
            bad = base / "x.csv"
            bad.write_text("username\n" + "a" * 200000 + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_username_file(bad)
            bad_json = base / "x.json"
            bad_json.write_text("{nope", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_username_file(bad_json)


class DependencyGapTests(unittest.TestCase):
    def test_broken_metadata_does_not_crash_diagnostics(self) -> None:
        def bad_version(_name: str) -> str:
            raise ValueError("bad metadata")

        result = check_dependency(
            "requests",
            find_spec_fn=lambda _m: object(),
            import_fn=lambda _m: object(),
            version_fn=bad_version,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["detail"], "version metadata unavailable")


class ProfileGapTests(unittest.TestCase):
    def test_hostile_and_mistyped_fields(self) -> None:
        class BadStr:
            def __str__(self) -> str:
                raise RuntimeError("boom")

        data = profile_to_dict(
            {
                "username": BadStr(),
                "biography": b"hello",
                "followers": 1234.0,
                "is_private": "false",
                "is_verified": "true",
            }
        )
        self.assertEqual(data["username"], "")
        self.assertEqual(data["biography"], "hello")
        self.assertEqual(data["followers"], 1234)
        self.assertFalse(data["is_private"])
        self.assertTrue(data["is_verified"])

    def test_non_binary_download_chunk_rejected(self) -> None:
        class Response:
            headers = {"Content-Type": "image/jpeg"}

            def raise_for_status(self) -> None:
                return None

            def iter_content(self, chunk_size: int = 1):
                yield "not-bytes"

            def close(self) -> None:
                return None

        class Session:
            def get(self, *_args, **_kwargs):
                return Response()

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/a.jpg",
                    Path(tmp) / "a.jpg",
                    session=Session(),
                    retries=1,
                )


class InputGapTests(unittest.TestCase):
    def test_non_string_inputs_do_not_crash(self) -> None:
        valid, _name, reasons = validate_username(123)  # type: ignore[arg-type]
        self.assertFalse(valid)
        self.assertTrue(reasons)
        self.assertEqual(analyze_bio(b"hi")["word_count"], 0)  # type: ignore[arg-type]
        self.assertEqual(analyze_bio("hi", 123)["links"], [])  # type: ignore[arg-type]
        self.assertEqual(extract_contacts(None), [])  # type: ignore[arg-type]
        self.assertFalse(compare_usernames(None, "abc")["first_valid"])  # type: ignore[arg-type]
        self.assertTrue(similar_usernames("abc", ["abd"], limit=1.5))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()

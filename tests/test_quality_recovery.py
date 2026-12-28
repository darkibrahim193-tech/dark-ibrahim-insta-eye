# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Regression tests for the quality-recovery fixes (mocks only).

No network, no real Instagram accounts: every HTTP interaction is a
synthetic fake session object.
"""

import json
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import MagicMock

from insta_eye.app import main as app_main
from insta_eye.compare import export_usernames, read_username_file
from insta_eye.config import Config, load_config
from insta_eye.errors import map_error
from insta_eye.extract import analyze_bio, extract_phones
from insta_eye.profile import (
    download_image,
    image_dimensions,
    profile_to_dict,
    validate_image_url,
)
from insta_eye.reports import generate_report, render_csv
from insta_eye.session import SessionManager
from insta_eye.snapshots import latest_diff, list_snapshots, save_snapshot
from insta_eye.username_intel import similar_usernames


def synthetic_png(width=8, height=8):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IEND", b"")
    )


def fake_session(body=b"", content_type="image/png", headers=None, side_effect=None):
    response = MagicMock()
    response.headers = {"Content-Type": content_type} if headers is None else headers
    response.iter_content.return_value = [body]
    response.raise_for_status.return_value = None
    session = MagicMock()
    if side_effect is not None:
        session.get.side_effect = side_effect
    else:
        session.get.return_value = response
    return session


class ConfigRobustnessTests(unittest.TestCase):
    def test_wrong_types_in_config_file_do_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "follower_cap": "abc", "posts_limit": None,
                "captions_scan_limit": [1], "snapshot_retention": True,
                "report_dir": 42, "session_dir": "",
            }), encoding="utf-8")
            cfg = load_config(path)
            self.assertEqual(cfg.follower_cap, 1000)
            self.assertEqual(cfg.posts_limit, 5)
            self.assertEqual(cfg.report_dir, "output")
            self.assertEqual(cfg.validate(), [])

    def test_numeric_strings_accepted(self):
        cfg = Config(follower_cap="250").normalized()  # type: ignore[arg-type]
        self.assertEqual(cfg.follower_cap, 250)


class DownloadHardeningTests(unittest.TestCase):
    def test_non_https_and_credential_urls_rejected(self):
        for url in ("http://example.com/p.jpg", "file:///etc/passwd",
                    "https://user:pass@example.com/p.jpg", "https:///p.jpg", ""):
            with self.assertRaises(ValueError, msg=url):
                validate_image_url(url)

    def test_garbage_bytes_rejected_even_without_content_type(self):
        session = fake_session(body=b"notanimage", headers={})
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "p.jpg"
            with self.assertRaises(ValueError):
                download_image("https://example.com/p.jpg", dest, session=session)
            self.assertFalse(dest.exists())

    def test_empty_body_rejected(self):
        session = fake_session(body=b"")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image("https://example.com/p.png", Path(tmp) / "p.png",
                               session=session)

    def test_declared_oversize_rejected_before_streaming(self):
        session = fake_session(
            body=synthetic_png(),
            headers={"Content-Type": "image/png", "Content-Length": "99999999"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image("https://example.com/p.png", Path(tmp) / "p.png",
                               session=session, max_bytes=1024)

    def test_transient_failure_retried_then_succeeds(self):
        good = fake_session(body=synthetic_png())
        session = MagicMock()
        session.get.side_effect = [ConnectionError("down"), good.get.return_value]
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image("https://example.com/p.png", Path(tmp) / "p.png",
                                  session=session, sleep_fn=lambda s: None)
            self.assertEqual(meta["format"], "png")
            self.assertEqual(session.get.call_count, 2)

    def test_rate_limit_never_retried(self):
        class TooManyRequestsException(Exception):
            pass

        session = fake_session(side_effect=TooManyRequestsException("429"))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TooManyRequestsException):
                download_image("https://example.com/p.png", Path(tmp) / "p.png",
                               session=session, sleep_fn=lambda s: None)
            self.assertEqual(session.get.call_count, 1)

    def test_webp_dimensions(self):
        vp8x = (b"RIFF" + struct.pack("<I", 22) + b"WEBPVP8X"
                + struct.pack("<I", 10) + b"\x00" * 4
                + (639).to_bytes(3, "little")
                + (479).to_bytes(3, "little"))
        self.assertEqual(image_dimensions(vp8x),
                         {"format": "webp", "width": 640, "height": 480})


class SnapshotOrderingTests(unittest.TestCase):
    def test_same_second_snapshots_order_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            for followers in (100, 150, 200):
                save_snapshot(Path(tmp),
                              {"username": "alice", "followers": followers},
                              retention=20, timestamp="20260101T000000Z")
            names = [p.name for p in list_snapshots(Path(tmp), "alice")]
            self.assertEqual(names[0], "snapshot-20260101T000000Z.json")
            diff = latest_diff(Path(tmp), "alice")
            self.assertEqual(diff["changes"]["followers"],
                             {"before": 150, "after": 200, "delta": 50})

    def test_prune_keeps_newest_same_second(self):
        with tempfile.TemporaryDirectory() as tmp:
            for followers in (100, 150, 200):
                save_snapshot(Path(tmp),
                              {"username": "alice", "followers": followers},
                              retention=2, timestamp="20260101T000000Z")
            diff = latest_diff(Path(tmp), "alice")
            self.assertEqual(diff["changes"]["followers"]["after"], 200)


class ReportSafetyTests(unittest.TestCase):
    def test_csv_formula_injection_neutralized(self):
        out = render_csv("t", {"bio": "=cmd|' /C calc'!A0", "name": "@evil"})
        self.assertIn("'=cmd", out)
        self.assertIn("'@evil", out)

    def test_same_second_reports_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = generate_report(Path(tmp), "alice", "t", {"a": 1},
                                    formats=("txt",), timestamp="20260101T000000Z")
            second = generate_report(Path(tmp), "alice", "t", {"a": 2},
                                     formats=("txt",), timestamp="20260101T000000Z")
            self.assertNotEqual(first, second)
            self.assertIn("a: 1", first[0].read_text(encoding="utf-8"))
            self.assertIn("a: 2", second[0].read_text(encoding="utf-8"))


class ExtractAccuracyTests(unittest.TestCase):
    def test_email_domain_is_not_a_mention(self):
        result = analyze_bio("mail hello@example.com or @realuser")
        self.assertEqual(result["mentions"], ["realuser"])

    def test_grouped_date_is_not_a_phone(self):
        values = [c.value for c in extract_phones("joined 2026 12 27, call 01712 345678")]
        self.assertNotIn("20261227", values)
        self.assertIn("01712345678", values)

    def test_bare_external_url_analyzed(self):
        result = analyze_bio("bio", "example.com/page")
        self.assertEqual(result["links"][0]["domain"], "example.com")


class SessionSafetyTests(unittest.TestCase):
    def test_logout_deletes_file_even_when_not_logged_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session-alice"
            path.write_text("synthetic", encoding="utf-8")
            manager = SessionManager(Path(tmp), loader_factory=MagicMock)
            manager.username = "alice"
            ok, _ = manager.logout()
            self.assertTrue(ok)
            self.assertFalse(path.exists())

    def test_two_factor_rejects_invalid_username_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = SessionManager(Path(tmp), loader_factory=MagicMock)
            ok, message = manager.two_factor_login("../evil", "123456")
            self.assertFalse(ok)
            self.assertIn("invalid username", message)

    def test_login_succeeds_even_if_session_save_fails(self):
        loader = MagicMock()
        loader.save_session_to_file.side_effect = OSError("disk full")
        with tempfile.TemporaryDirectory() as tmp:
            manager = SessionManager(Path(tmp), loader_factory=lambda: loader)
            ok, message = manager.login("alice", "synthetic-password")
            self.assertTrue(ok)
            self.assertIn("could not be saved", message)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions only")
    def test_session_file_precreated_owner_only(self):
        seen = {}

        def save(filename):
            seen["mode"] = oct(os.stat(filename).st_mode & 0o777)
            Path(filename).write_text("synthetic", encoding="utf-8")

        loader = MagicMock()
        loader.save_session_to_file.side_effect = save
        with tempfile.TemporaryDirectory() as tmp:
            manager = SessionManager(Path(tmp), loader_factory=lambda: loader)
            ok, _ = manager.login("alice", "synthetic-password")
            self.assertTrue(ok)
            self.assertEqual(seen["mode"], "0o600")


class MiscRegressionTests(unittest.TestCase):
    def test_map_error_429_needs_word_boundary(self):
        category, _ = map_error(Exception("user 14290 not found"))
        self.assertNotEqual(category, "rate_limited")
        self.assertEqual(map_error(Exception("HTTP 429 slow down"))[0],
                         "rate_limited")

    def test_profile_non_string_fields_coerced(self):
        data = profile_to_dict({"username": "alice", "biography": 123,
                                "userid": "42", "external_url": None})
        self.assertEqual(data["biography"], "123")
        self.assertIsNone(data["userid"])

    def test_similar_usernames_deduped(self):
        matches = similar_usernames("alice", ["alicf", "alicf"])
        self.assertEqual(len(matches), 1)

    def test_json_list_wrong_shape_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "u.json"
            path.write_text(json.dumps({"data": ["alice"]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                read_username_file(path)

    def test_export_rejects_unknown_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                export_usernames(Path(tmp) / "x.txt", ["alice"], "../../evil")

    def test_cli_help_and_version_exit_cleanly(self):
        with self.assertRaises(SystemExit) as ctx:
            app_main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        with self.assertRaises(SystemExit) as ctx:
            app_main(["--nonsense"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()

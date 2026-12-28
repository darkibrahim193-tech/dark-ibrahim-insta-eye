# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 5 security regression tests (mocked, no real credentials)."""

from __future__ import annotations

import json
import logging
import os
import stat
import tempfile
import unittest
from pathlib import Path

from insta_eye.compare import read_username_file
from insta_eye.config import load_config
from insta_eye.errors import (
    SensitiveDataFilter,
    map_error,
    redact_text,
    sanitize_log_text,
)
from insta_eye.profile import download_image, validate_image_url
from insta_eye.reports import list_reports, render_csv, render_json
from insta_eye.session import SessionManager, delete_session, save_session
from insta_eye.storage import atomic_write_text, safe_filename
from insta_eye.ui import sanitize_terminal_text
from insta_eye.username_intel import compare_usernames, levenshtein
from insta_eye.validation import confined_path

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6300010000050001"
    "0d0a2db40000000049454e44ae426082"
)


class FakeResponse:
    def __init__(self, status=200, headers=None, body=PNG):
        self.status_code = status
        self.headers = headers or {
            "Content-Type": "image/png",
            "Content-Length": str(len(body)),
        }
        self._body = body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size=65536):
        yield self._body

    def close(self):
        pass


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        assert kwargs.get("allow_redirects") is False
        return self.responses.pop(0)


class TestRedaction(unittest.TestCase):
    def test_credential_shapes_redacted(self):
        cases = [
            '{"password": "hunter2"}',
            "password is hunter2",
            "Cookie: sessionid=abc; csrftoken=xyz",
            "Set-Cookie: sessionid=abc; Path=/",
            "https://user:pass@example.com/x",
            "api_key=abc123",
            "Authorization: Basic dXNlcjpwYXNz",
            "Bearer abc.def.ghi",
            "token='abc123'",
        ]
        for text in cases:
            cleaned = redact_text(text)
            for secret in ("hunter2", "abc123", "dXNlcjpwYXNz",
                           "sessionid=abc", "user:pass"):
                self.assertNotIn(secret, cleaned, text)

    def test_normal_text_kept(self):
        self.assertEqual(redact_text("profile loaded ok"),
                         "profile loaded ok")

    def test_log_injection_neutralized(self):
        cleaned = sanitize_log_text("user\nFAKE LOG\r\nnext\ttab")
        self.assertNotIn("\n", cleaned)
        self.assertNotIn("\r", cleaned)
        self.assertIn("\\n", cleaned)

    def test_filter_sanitizes_traceback(self):
        record = logging.LogRecord(
            "insta_eye.x", logging.ERROR, __file__, 1,
            "failed password=hunter2\nFAKE", (), None,
        )
        try:
            raise ValueError("token=abc123\nFORGED")
        except ValueError:
            import sys
            record.exc_info = sys.exc_info()
        self.assertTrue(SensitiveDataFilter().filter(record))
        rendered = record.msg + (record.exc_text or "")
        self.assertNotIn("hunter2", rendered)
        self.assertNotIn("abc123", rendered)
        self.assertNotIn("\nFAKE", record.msg)

    def test_error_message_no_leak(self):
        _, message = map_error(
            RuntimeError("login failed password=hunter2")
        )
        self.assertNotIn("hunter2", message)


class TestTerminalSanitization(unittest.TestCase):
    def test_ansi_and_osc_stripped(self):
        raw = "hi \x1b[31mRED\x1b[0m \x1b]8;;http://evil\x07link\x1b]8;;\x07"
        cleaned = sanitize_terminal_text(raw)
        self.assertNotIn("\x1b", cleaned)
        self.assertIn("RED", cleaned)
        self.assertIn("link", cleaned)

    def test_control_and_bidi_stripped_newline_kept(self):
        cleaned = sanitize_terminal_text("a\x07b\u202ec\nd")
        self.assertEqual(cleaned, "abc\nd")


class TestSsrfGuard(unittest.TestCase):
    def test_private_hosts_rejected(self):
        for url in (
            "https://127.0.0.1/x.jpg",
            "https://10.0.0.5/x.jpg",
            "https://192.168.1.1/x.jpg",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/x.jpg",
            "https://localhost/x.jpg",
            "https://printer.local/x.jpg",
            "https://example.com:8443/x.jpg",
            "http://example.com/x.jpg",
        ):
            with self.assertRaises(ValueError, msg=url):
                validate_image_url(url)

    def test_public_hosts_accepted(self):
        validate_image_url("https://scontent.cdninstagram.com/x.jpg")
        validate_image_url("https://8.8.8.8/x.jpg")

    def test_redirect_to_private_blocked(self):
        session = FakeSession([
            FakeResponse(302, {"Location": "https://127.0.0.1/admin"}),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/p.png", Path(tmp) / "p.png",
                    session=session,
                )
            self.assertEqual(session.urls, ["https://example.com/p.png"])

    def test_redirect_downgrade_blocked(self):
        session = FakeSession([
            FakeResponse(302, {"Location": "http://example.com/p.png"}),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/p.png", Path(tmp) / "p.png",
                    session=session,
                )

    def test_safe_redirect_followed(self):
        session = FakeSession([
            FakeResponse(302, {"Location": "https://cdn.example.com/p.png"}),
            FakeResponse(200),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image(
                "https://example.com/p.png", Path(tmp) / "p.png",
                session=session,
            )
            self.assertTrue(meta["integrity_verified"])

    def test_dns_resolving_private_blocked(self):
        session = FakeSession([FakeResponse(200)])
        resolver = lambda *a, **k: [(2, 1, 6, "", ("192.168.1.1", 443))]  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://evil.example/p.png", Path(tmp) / "p.png",
                    session=session, resolver=resolver,
                )
            self.assertEqual(session.urls, [])


class TestLocalData(unittest.TestCase):
    def test_session_permissions_and_logout_cleanup(self):
        class Loader:
            def save_session_to_file(self, path):
                Path(path).write_text("fake-session", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            path = save_session(Loader(), Path(tmp), "some.user")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertTrue(delete_session(Path(tmp), "some.user"))
            self.assertFalse(path.exists())

    def test_oversized_session_rejected(self):
        manager = SessionManager(Path(tempfile.mkdtemp()))
        path = manager.session_dir / "session-some.user"
        path.write_bytes(b"x" * (6 * 1024 * 1024))
        ok, message = manager.try_saved_session("some.user")
        self.assertFalse(ok)
        self.assertIn("invalid", message)

    def test_atomic_write_never_world_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "report.txt"
            target.write_text("old", encoding="utf-8")
            if os.name == "posix":
                os.chmod(target, 0o666)
            atomic_write_text(target, "new")
            if os.name == "posix":
                mode = stat.S_IMODE(target.stat().st_mode)
                self.assertEqual(mode & 0o007, 0)
            self.assertEqual(target.read_text(encoding="utf-8"), "new")

    def test_oversized_config_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            cfg.write_text(
                json.dumps({"log_level": "DEBUG", "pad": "x" * 2_000_000}),
                encoding="utf-8",
            )
            self.assertEqual(load_config(cfg, environ={}).log_level, "WARNING")

    def test_report_search_does_not_follow_symlink_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            outside = Path(tmp) / "outside" / "reports"
            outside.mkdir(parents=True)
            (outside / "secret.txt").write_text("x", encoding="utf-8")
            (base / "user" / "reports").mkdir(parents=True)
            try:
                (base / "link").symlink_to(
                    Path(tmp) / "outside", target_is_directory=True
                )
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertEqual(list_reports(base), [])


class TestInputBounds(unittest.TestCase):
    def test_traversal_and_unsafe_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                confined_path(Path(tmp), "..", "escape.txt")
        self.assertNotIn("/", safe_filename("../../etc/passwd"))
        self.assertNotIn("\x1b", safe_filename("a\x1b[31mb.jpg"))

    def test_command_injection_string_is_inert_data(self):
        # No shell anywhere: the string is just an invalid username.
        from insta_eye.validation import validate_username
        valid, _, _ = validate_username("x; rm -rf /")
        self.assertFalse(valid)

    def test_csv_formula_and_malformed_inputs(self):
        rendered = render_csv("t", {"bio": "=cmd|' /C calc'!A0"})
        self.assertIn("'=cmd", rendered)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "list.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_username_file(bad)
            bad_csv = Path(tmp) / "list.csv"
            bad_csv.write_bytes(b'"unclosed\n' + b"x" * 10)
            # csv module is lenient; must not crash with a traceback type
            try:
                read_username_file(bad_csv)
            except ValueError:
                pass

    def test_deep_nesting_bounded(self):
        data = current = {}
        for _ in range(200):
            current["a"] = {}
            current = current["a"]
        self.assertIn("nested data omitted", render_json("t", data))

    def test_overlong_compare_bounded(self):
        result = compare_usernames("a" * 100_000, "b" * 100_000)
        self.assertLessEqual(result["edit_distance"], 200)
        self.assertLessEqual(levenshtein("x" * 5000, "y" * 5000), 200)

    def test_dependency_compat_declared(self):
        from insta_eye.dependencies import DEPENDENCIES, version_in_range
        self.assertEqual(
            {d[0] for d in DEPENDENCIES},
            {"instaloader", "requests", "rich", "pyfiglet"},
        )
        self.assertTrue(version_in_range("2.32.4", "2.32.4", "3"))
        self.assertFalse(version_in_range("2.31.0", "2.32.4", "3"))


if __name__ == "__main__":
    unittest.main()

# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 3 OSINT engine tests: URL parsing, error codes, field
metadata, Retry-After, config, export integrity. All mocked."""

import json
import tempfile
import unittest
from pathlib import Path

from insta_eye.config import Config, load_config
from insta_eye.errors import classify_error, error_info, map_error
from insta_eye.profile import (
    analyze_profile,
    download_image,
    profile_fields,
    profile_to_dict,
    retry_after_seconds,
)
from insta_eye.reports import render_csv, render_json
from insta_eye.validation import parse_profile_reference

PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6360000000020001e221bc3300000000"
    "49454e44ae426082"
)


class ParseProfileReferenceTests(unittest.TestCase):
    def test_plain_and_at_username(self):
        self.assertEqual(parse_profile_reference("dark.ibrahim")[:2],
                         (True, "dark.ibrahim"))
        self.assertEqual(parse_profile_reference(" @Dark_Ibrahim ")[:2],
                         (True, "Dark_Ibrahim"))

    def test_profile_urls(self):
        for raw in (
            "https://www.instagram.com/dark.ibrahim/",
            "https://instagram.com/dark.ibrahim?hl=en",
            "http://m.instagram.com/dark.ibrahim",
            "instagram.com/dark.ibrahim/",
            "www.instagram.com/dark.ibrahim#top",
        ):
            valid, name, _ = parse_profile_reference(raw)
            self.assertTrue(valid, raw)
            self.assertEqual(name, "dark.ibrahim", raw)

    def test_feature_and_foreign_urls_rejected(self):
        for raw in (
            "https://www.instagram.com/p/ABC123/",
            "https://www.instagram.com/reel/ABC123/",
            "https://www.instagram.com/stories/someone/123/",
            "https://www.instagram.com/explore/",
            "https://www.instagram.com/accounts/login/",
            "https://evil.example.com/dark.ibrahim",
            "https://instagram.com.evil.example/dark.ibrahim",
            "https://user:pass@instagram.com/dark.ibrahim",
            "https://instagram.com:8443/dark.ibrahim",
            "https://instagram.com/dark.ibrahim/extra",
            "https://instagram.com/%64ark.ibrahim",
            "ftp://instagram.com/dark.ibrahim",
        ):
            valid, _, reasons = parse_profile_reference(raw)
            self.assertFalse(valid, raw)
            self.assertTrue(reasons, raw)

    def test_control_and_overlong_rejected(self):
        self.assertFalse(parse_profile_reference("dark\x00ibrahim")[0])
        self.assertFalse(parse_profile_reference("a" * 301)[0])
        self.assertFalse(parse_profile_reference("")[0])
        self.assertFalse(parse_profile_reference(None)[0])


class _LoginRequired(Exception):
    pass


_LoginRequired.__name__ = "LoginRequiredException"


class _Profile:
    username = "dark.ibrahim"
    full_name = "Dark Ibrahim"
    userid = 42
    biography = ""
    followers = 100
    followees = 10
    mediacount = 5
    is_private = False
    is_verified = False
    is_business_account = False
    profile_pic_url = "https://example.com/p.jpg"

    @property
    def external_url(self):
        raise _LoginRequired("login required")


class FieldMetadataTests(unittest.TestCase):
    def test_availability_distinctions(self):
        fields = profile_fields(_Profile(), collected_at="2026-01-01T00:00:00+00:00")
        self.assertEqual(fields["username"]["availability"], "available")
        self.assertEqual(fields["biography"]["availability"], "empty")
        self.assertEqual(fields["is_private"]["availability"], "available")
        self.assertIs(fields["is_private"]["value"], False)
        self.assertEqual(fields["external_url"]["availability"], "restricted")
        self.assertIn("login_required", fields["external_url"]["explanation"])
        self.assertEqual(fields["username"]["source"],
                         "instagram_public_profile")
        self.assertEqual(fields["username"]["collected_at"],
                         "2026-01-01T00:00:00+00:00")

    def test_existing_dict_contract_unchanged(self):
        data = profile_to_dict(_Profile())
        self.assertEqual(data["username"], "dark.ibrahim")
        self.assertEqual(data["external_url"], "")
        self.assertEqual(data["unavailable_fields"],
                         {"external_url": "login_required"})
        analysis = analyze_profile(_Profile())
        self.assertIn("fields", analysis)
        self.assertEqual(analysis["account_type"], "public")


class ErrorClassificationTests(unittest.TestCase):
    def test_stable_codes_and_suggestions(self):
        info = classify_error(ModuleNotFoundError("instaloader"), "app")
        self.assertEqual(info.code, "IE-4001")
        self.assertEqual(info.category, "dependency_unavailable")
        self.assertEqual(info.module, "app")
        self.assertIn("--diagnostics", info.suggestion)
        self.assertEqual(classify_error(TimeoutError("slow")).category,
                         "timeout")
        self.assertEqual(
            classify_error(ValueError("invalid username: x")).code, "IE-1001")
        self.assertEqual(
            error_info("invalid_profile_url").code, "IE-1002")
        self.assertEqual(error_info("rate_limited").severity, "warning")
        self.assertEqual(error_info("nonsense").category, "error")

    def test_map_error_contract_preserved_and_redacted(self):
        category, message = map_error(TimeoutError("slow"))
        self.assertEqual(category, "timeout")
        info = classify_error(RuntimeError("token=abc123 failed"))
        self.assertNotIn("abc123", info.message)


class _Response:
    def __init__(self, status=200, body=PNG_1X1, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {"Content-Type": "image/png"}

    def raise_for_status(self):
        if self.status_code >= 400:
            exc = RuntimeError(f"HTTP {self.status_code}")
            exc.response = self
            raise exc

    def iter_content(self, chunk_size=65536):
        yield self._body

    def close(self):
        pass


class _Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, **kwargs):
        self.calls += 1
        return self.responses.pop(0)


class NetworkReliabilityTests(unittest.TestCase):
    def test_retry_after_honoured_and_capped(self):
        exc = RuntimeError("HTTP 503")
        exc.response = _Response(503, headers={"Retry-After": "7"})
        self.assertEqual(retry_after_seconds(exc), 7.0)
        exc.response = _Response(503, headers={"Retry-After": "99999"})
        self.assertEqual(retry_after_seconds(exc), 30.0)
        exc.response = _Response(503, headers={"Retry-After": "junk"})
        self.assertIsNone(retry_after_seconds(exc))

    def test_5xx_retried_with_retry_after_then_succeeds(self):
        session = _Session([
            _Response(503, headers={"Retry-After": "3"}),
            _Response(200),
        ])
        sleeps = []
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image(
                "https://example.com/p.png", Path(tmp) / "p.png",
                session=session, retries=2, sleep_fn=sleeps.append,
            )
        self.assertEqual(meta["format"], "png")
        self.assertEqual(session.calls, 2)
        self.assertEqual(sleeps, [3.0])

    def test_429_and_4xx_never_retried(self):
        for status in (429, 404, 403):
            session = _Session([_Response(status)])
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(RuntimeError):
                    download_image(
                        "https://example.com/p.png", Path(tmp) / "p.png",
                        session=session, retries=5,
                        sleep_fn=lambda s: None,
                    )
            self.assertEqual(session.calls, 1, status)

    def test_retries_zero_disables_and_cap_enforced(self):
        session = _Session([_Response(503)])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                download_image(
                    "https://example.com/p.png", Path(tmp) / "p.png",
                    session=session, retries=0, sleep_fn=lambda s: None,
                )
        self.assertEqual(session.calls, 1)


class ConfigAndExportTests(unittest.TestCase):
    def test_download_settings_configurable_and_clamped(self):
        cfg = Config(download_timeout=999, download_retries=99).normalized()
        self.assertEqual(cfg.download_timeout, 120)
        self.assertEqual(cfg.download_retries, 5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps(
                {"download_timeout": 45, "download_retries": 1}))
            loaded = load_config(path, environ={})
        self.assertEqual(loaded.download_timeout, 45)
        self.assertEqual(loaded.download_retries, 1)
        # Old config files without the new keys still load.
        self.assertEqual(Config().download_timeout, 30)

    def test_json_export_unicode_and_unusual_values(self):
        text = render_json("Profile", {
            "name": "ইব্রাহিম", "tags": {"b", "a"},
            "raw": b"bytes", "missing": None, "pair": (1, 2),
        })
        payload = json.loads(text)
        self.assertEqual(payload["data"]["name"], "ইব্রাহিম")
        self.assertEqual(payload["data"]["tags"], ["a", "b"])
        self.assertEqual(payload["data"]["raw"], "bytes")
        self.assertIsNone(payload["data"]["missing"])
        self.assertEqual(payload["data"]["pair"], [1, 2])

    def test_csv_formula_escaping_leading_space(self):
        text = render_csv("x", {"a": "  =SUM(A1:A9)", "b": "@cmd",
                                 "c": "normal", "d": None})
        self.assertIn("'  =SUM(A1:A9)", text)
        self.assertIn("'@cmd", text)
        self.assertIn("c,normal", text)


if __name__ == "__main__":
    unittest.main()

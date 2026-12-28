# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 02 (Download Profile Picture) handler/security tests.

Mocked profile, HTTP session and DNS resolver only: no live
Instagram or CDN requests. Covers the verified result display,
the opt-in original-filename setting, and DNS-rebinding guards
(mixed answers, public-to-private flips, CNAME-to-private and
fail-closed resolution).
"""

import io
import json
import re
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config, load_config  # noqa: E402
from insta_eye.profile import download_image, validate_image_url  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def synthetic_png(width=320, height=240):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="",
        external_url="",
        followers=1000,
        followees=100,
        mediacount=25,
        is_private=False,
        is_verified=False,
        is_business_account=True,
        profile_pic_url="https://cdn.example.com/photos/original-name.jpg",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class LoginRequiredException(Exception):
    pass


class RestrictedPictureProfile:
    username = "dark.ibrahim"
    full_name = "DARK IBRAHIM"
    userid = 12345
    biography = ""
    external_url = ""
    followers = 1000
    followees = 100
    mediacount = 25
    is_private = False
    is_verified = False
    is_business_account = True

    @property
    def profile_pic_url(self):
        raise LoginRequiredException("login")


class FakeResponse:
    def __init__(self, status=200, headers=None, body=None):
        self.status_code = status
        self._body = synthetic_png() if body is None else body
        self.headers = headers or {
            "Content-Type": "image/png",
            "Content-Length": str(len(self._body)),
        }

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


def dns_answer(address, canonical=""):
    family = 10 if ":" in address else 2
    return [(family, 1, 6, canonical, (address, 443))]


class Harness:
    def __init__(self, tmp, answers=(), config=None, width=80):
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
        if config is None:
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
        return ANSI_RE.sub("", self.buf.getvalue())

    def close(self):
        ui.console = self.old_console


def meta_for(path, duplicate=False):
    return {
        "path": str(path),
        "size_kb": 1.5,
        "size_bytes": 1536,
        "format": "png",
        "width": 320,
        "height": 240,
        "sha256": "a" * 64,
        "duplicate": duplicate,
        "integrity_verified": True,
    }


class ConfigSettingTests(unittest.TestCase):
    def test_default_off_and_coercion(self):
        self.assertFalse(Config().keep_original_filename)
        self.assertTrue(
            Config(keep_original_filename="yes").normalized()
            .keep_original_filename
        )
        self.assertTrue(
            Config(keep_original_filename=1).normalized()
            .keep_original_filename
        )
        self.assertFalse(
            Config(keep_original_filename="junk").normalized()
            .keep_original_filename
        )
        self.assertEqual(Config().validate(), [])

    def test_env_and_file_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps({"keep_original_filename": True}),
                encoding="utf-8",
            )
            self.assertTrue(
                load_config(path, environ={}).keep_original_filename
            )
            self.assertFalse(
                load_config(
                    path,
                    environ={
                        "INSTA_EYE_KEEP_ORIGINAL_FILENAME": "false"
                    },
                ).keep_original_filename
            )

    def test_settings_view_lists_setting(self):
        keys = [
            key
            for _group, fields in ui.SETTINGS_GROUPS
            for key, _explanation in fields
        ]
        self.assertIn("keep_original_filename", keys)
        self.assertEqual(set(keys), set(Config().to_dict()))


class HandlerTests(unittest.TestCase):
    def run_handler(self, tmp, answers, profile=None, config=None,
                    meta=None, side_effect=None):
        harness = Harness(tmp, answers=answers, config=config)
        try:
            if meta is None:
                meta = meta_for(
                    Path(tmp) / "output" / "dark.ibrahim"
                    / "profile_pic.png"
                )
            with patch.object(
                harness.app, "get_profile",
                return_value=profile if profile is not None
                else fake_profile(),
            ), patch(
                "insta_eye.app.download_image",
                return_value=meta, side_effect=side_effect,
            ) as download:
                harness.app.download_profile_pic()
            return harness, download
        except Exception:
            harness.close()
            raise

    def test_happy_path_default_name_and_verified_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, download = self.run_handler(tmp, ["dark.ibrahim"])
            try:
                destination = download.call_args.args[1]
                self.assertEqual(destination.name, "profile_pic.jpg")
                out = " ".join(harness.output().split())
                self.assertIn("Saved to", out)
                self.assertIn("Format: PNG", out)
                self.assertIn("Dimensions: 320x240", out)
                self.assertIn("Size: 1.5 KB", out)
                self.assertIn("SHA-256 aaaaaaaaaaaa... verified", out)
            finally:
                harness.close()

    def test_duplicate_display_includes_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = meta_for(
                Path(tmp) / "profile_pic.png", duplicate=True
            )
            harness, _download = self.run_handler(
                tmp, ["dark.ibrahim"], meta=meta
            )
            try:
                out = " ".join(harness.output().split())
                self.assertIn("Already downloaded (identical file)", out)
                self.assertIn("SHA-256 aaaaaaaaaaaa... verified", out)
            finally:
                harness.close()

    def test_unknown_dimensions_reported_accurately(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = meta_for(Path(tmp) / "profile_pic.png")
            meta["width"] = None
            meta["height"] = None
            harness, _download = self.run_handler(
                tmp, ["dark.ibrahim"], meta=meta
            )
            try:
                self.assertIn(
                    "Dimensions: dimensions unknown", harness.output()
                )
            finally:
                harness.close()

    def test_keep_original_filename_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=tmp,
                keep_original_filename=True,
            )
            harness, download = self.run_handler(
                tmp, ["dark.ibrahim"], config=config
            )
            try:
                destination = download.call_args.args[1]
                self.assertEqual(destination.name, "original-name.jpg")
                self.assertEqual(
                    destination.parent.name, "dark.ibrahim"
                )
            finally:
                harness.close()

    def test_keep_original_malicious_basename_sanitized(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=tmp,
                keep_original_filename=True,
            )
            profile = fake_profile(
                profile_pic_url=(
                    "https://cdn.example.com/"
                    "%2e%2e%2f%2e%2e%2fevil.exe?x=1"
                )
            )
            harness, download = self.run_handler(
                tmp, ["dark.ibrahim"], profile=profile, config=config
            )
            try:
                destination = download.call_args.args[1]
                self.assertEqual(destination.name, "evil.exe")
                self.assertEqual(
                    destination.parent,
                    Path(tmp) / "output" / "dark.ibrahim",
                )
            finally:
                harness.close()

    def test_blank_and_invalid_input_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, download = self.run_handler(tmp, [""])
            try:
                download.assert_not_called()
                self.assertIn("CANCELLED", harness.output())
            finally:
                harness.close()
        with tempfile.TemporaryDirectory() as tmp:
            harness, download = self.run_handler(
                tmp, ["bad name!", ""]
            )
            try:
                download.assert_not_called()
                self.assertIn("[IE-1001]", harness.output())
            finally:
                harness.close()

    def test_restricted_and_missing_picture_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, download = self.run_handler(
                tmp, ["dark.ibrahim"], profile=RestrictedPictureProfile()
            )
            try:
                download.assert_not_called()
                out = " ".join(harness.output().split())
                self.assertIn("login required", out)
            finally:
                harness.close()
        with tempfile.TemporaryDirectory() as tmp:
            harness, download = self.run_handler(
                tmp, ["dark.ibrahim"],
                profile=fake_profile(profile_pic_url=""),
            )
            try:
                download.assert_not_called()
                self.assertIn(
                    "No profile picture URL available",
                    harness.output(),
                )
            finally:
                harness.close()

    def test_write_error_shows_stable_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _download = self.run_handler(
                tmp, ["dark.ibrahim"],
                side_effect=PermissionError("read-only folder"),
            )
            try:
                out = harness.output()
                self.assertIn("[IE-6005]", out)
                self.assertIn("Next:", out)
            finally:
                harness.close()

    def test_configuration_manager_accepts_boolean(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp,
                answers=["1", "keep_original_filename", "true", "y"],
            )
            try:
                harness.app.configuration_manager()
                self.assertTrue(
                    harness.app.config.keep_original_filename
                )
                saved = json.loads(
                    (Path(tmp) / "config.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertIs(saved["keep_original_filename"], True)
            finally:
                harness.close()


class DnsRebindingGuardTests(unittest.TestCase):
    def test_mixed_public_private_answer_refused(self):
        session = FakeSession([FakeResponse()])
        resolver = lambda *a, **k: (  # noqa: E731
            dns_answer("8.8.8.8") + dns_answer("192.168.1.1")
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "non-public"):
                download_image(
                    "https://cdn.example.com/p.png",
                    Path(tmp) / "p.png",
                    session=session, resolver=resolver,
                )
            self.assertEqual(session.urls, [])

    def test_public_to_private_flip_on_redirect_refused(self):
        session = FakeSession([
            FakeResponse(
                302, {"Location": "https://cdn2.example.com/p.png"}
            ),
            FakeResponse(),
        ])
        answers = iter([
            dns_answer("8.8.8.8"),
            dns_answer("10.0.0.5"),
        ])
        resolver = lambda *a, **k: next(answers)  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "non-public"):
                download_image(
                    "https://cdn.example.com/p.png",
                    Path(tmp) / "p.png",
                    session=session, resolver=resolver,
                )
            # Only the first (public) hop was requested.
            self.assertEqual(
                session.urls, ["https://cdn.example.com/p.png"]
            )

    def test_cname_to_private_refused(self):
        session = FakeSession([FakeResponse()])
        resolver = lambda *a, **k: dns_answer(  # noqa: E731
            "8.8.8.8", canonical="printer.local"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "not a public"):
                download_image(
                    "https://cdn.example.com/p.png",
                    Path(tmp) / "p.png",
                    session=session, resolver=resolver,
                )
            self.assertEqual(session.urls, [])

    def test_resolution_failure_and_empty_answer_fail_closed(self):
        def failing(*args, **kwargs):
            raise OSError("dns down")

        for resolver in (failing, lambda *a, **k: []):
            session = FakeSession([FakeResponse()])
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(
                    ConnectionError, "resolved safely"
                ):
                    download_image(
                        "https://cdn.example.com/p.png",
                        Path(tmp) / "p.png",
                        session=session, resolver=resolver,
                        retries=0,
                    )
                self.assertEqual(session.urls, [])

    def test_embedded_private_ipv6_refused(self):
        for url in (
            "https://[::ffff:127.0.0.1]/p.png",
            "https://[64:ff9b::7f00:1]/p.png",
            "https://[64:ff9b::a9fe:a9fe]/p.png",
        ):
            with self.assertRaises(ValueError, msg=url):
                validate_image_url(url)
        validate_image_url("https://[64:ff9b::808:808]/p.png")


class DownloadBehaviourTests(unittest.TestCase):
    def test_collision_and_extension_correction_preserved(self):
        data = synthetic_png()
        session = FakeSession([FakeResponse(body=data)])
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "original-name.png"
            existing.write_bytes(b"owner file")
            meta = download_image(
                "https://cdn.example.com/original-name.jpg",
                Path(tmp) / "original-name.jpg",
                session=session,
            )
            self.assertEqual(existing.read_bytes(), b"owner file")
            self.assertTrue(meta["path"].endswith("original-name_1.png"))
            self.assertEqual(meta["format"], "png")
            self.assertEqual((meta["width"], meta["height"]), (320, 240))

    def test_incomplete_and_wrong_signature_discarded(self):
        data = synthetic_png()
        incomplete = FakeSession([
            FakeResponse(
                headers={
                    "Content-Type": "image/png",
                    "Content-Length": str(len(data)),
                },
                body=data[:20],
            )
        ])
        wrong = FakeSession([
            FakeResponse(body=b"not an image at all........")
        ])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                download_image(
                    "https://cdn.example.com/p.png",
                    Path(tmp) / "p.png", session=incomplete,
                )
            with self.assertRaises(ValueError):
                download_image(
                    "https://cdn.example.com/p.png",
                    Path(tmp) / "p.png", session=wrong,
                )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_retry_after_honoured_for_transient_failure(self):
        class TransientConnectionError(ConnectionError):
            pass

        failure = TransientConnectionError("dropped")
        failure.response = SimpleNamespace(
            status_code=503, headers={"Retry-After": "3"}
        )
        session = MagicMock()
        session.get.side_effect = [failure, FakeResponse()]
        sleeps = []
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image(
                "https://cdn.example.com/p.png",
                Path(tmp) / "p.png",
                session=session, retries=1,
                sleep_fn=sleeps.append,
            )
            self.assertTrue(meta["integrity_verified"])
            self.assertEqual(sleeps, [3.0])
            self.assertEqual(session.get.call_count, 2)


if __name__ == "__main__":
    unittest.main()

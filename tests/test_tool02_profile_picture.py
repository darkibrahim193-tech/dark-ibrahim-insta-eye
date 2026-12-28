# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 02 (Download Profile Picture HD) independent-audit tests.

Mocked HTTP/profile only: no live Instagram or CDN requests.
Covers defects found in the Phase 02 audit: truncated images
accepted as verified, JPEG dimensions beyond a fixed head buffer,
invalid/encoded Content-Length handling, duplicate detection
across names, HD URL preference and handler folder failures.
"""

import io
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
from insta_eye.config import Config  # noqa: E402
from insta_eye.profile import download_image, image_dimensions  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def synthetic_png(width=320, height=240, complete=True):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    body = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    return body + chunk(b"IEND", b"") if complete else body


def synthetic_jpeg(pad_segments=0, complete=True, fill=False):
    app = b""
    remaining = pad_segments
    while remaining > 0:
        take = min(remaining, 60000)
        app += b"\xff\xe0" + struct.pack(">H", take + 2) + b"X" * take
        remaining -= take
    sof = (
        (b"\xff\xff\xff" if fill else b"\xff") + b"\xc0"
        + struct.pack(">H", 17) + b"\x08"
        + struct.pack(">HH", 480, 640)
        + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    )
    scan = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xfb\xff\x00\xd2"
    return b"\xff\xd8" + app + sof + scan + (b"\xff\xd9" if complete else b"")


class FakeResponse:
    def __init__(self, body, headers=None):
        self.status_code = 200
        self._body = body
        self.headers = headers if headers is not None else {
            "Content-Type": "image/png",
            "Content-Length": str(len(body)),
        }

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=65536):
        for index in range(0, len(self._body), chunk_size):
            yield self._body[index:index + chunk_size]

    def close(self):
        pass


class FakeSession:
    def __init__(self, body, headers=None):
        self.response = FakeResponse(body, headers)

    def get(self, url, **kwargs):
        return self.response


def download(tmp, body, headers=None, name="profile_pic.jpg"):
    return download_image(
        "https://cdn.example.com/pic.jpg",
        Path(tmp) / name,
        session=FakeSession(body, headers),
        retries=0,
    )


class CompletenessTests(unittest.TestCase):
    def test_truncated_png_without_content_length_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "truncated"):
                download(tmp, synthetic_png(complete=False),
                         {"Content-Type": "image/png"})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_truncated_jpeg_without_eoi_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "truncated"):
                download(tmp, synthetic_jpeg(complete=False),
                         {"Content-Type": "image/jpeg"})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_jpeg_dimensions_beyond_head_buffer(self):
        body = synthetic_jpeg(pad_segments=70000)
        with tempfile.TemporaryDirectory() as tmp:
            meta = download(tmp, body, {
                "Content-Type": "image/jpeg",
                "Content-Length": str(len(body)),
            })
            self.assertEqual((meta["width"], meta["height"]), (640, 480))

    def test_jpeg_fill_bytes_before_sof(self):
        meta = image_dimensions(synthetic_jpeg(fill=True))
        self.assertEqual((meta["width"], meta["height"]), (640, 480))
        with tempfile.TemporaryDirectory() as tmp:
            body = synthetic_jpeg(fill=True)
            meta = download(tmp, body, {
                "Content-Type": "image/jpeg",
                "Content-Length": str(len(body)),
            })
            self.assertEqual(meta["format"], "jpeg")

    def test_negative_content_length_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = download(tmp, synthetic_png(), {
                "Content-Type": "image/png", "Content-Length": "-5",
            })
            self.assertEqual(meta["format"], "png")

    def test_encoded_content_length_not_compared_to_decoded(self):
        body = synthetic_png()
        with tempfile.TemporaryDirectory() as tmp:
            meta = download(tmp, body, {
                "Content-Type": "image/png",
                "Content-Length": str(len(body) - 10),
                "Content-Encoding": "gzip",
            })
            self.assertEqual(meta["size_bytes"], len(body))

    def test_duplicate_under_different_name_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "other_name.png"
            existing.write_bytes(synthetic_png())
            meta = download(tmp, synthetic_png())
            self.assertTrue(meta["duplicate"])
            self.assertEqual(Path(meta["path"]).name, "other_name.png")
            self.assertEqual(
                [p.name for p in Path(tmp).iterdir()], ["other_name.png"]
            )

    def test_duplicate_numbered_gap_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "profile_pic.png").write_bytes(
                synthetic_png(11, 11)
            )
            (Path(tmp) / "profile_pic_5.png").write_bytes(synthetic_png())
            meta = download(tmp, synthetic_png())
            self.assertTrue(meta["duplicate"])
            self.assertEqual(Path(meta["path"]).name, "profile_pic_5.png")


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim", full_name="DARK IBRAHIM", userid=1,
        biography="", external_url="", followers=1, followees=1,
        mediacount=1, is_private=False, is_verified=False,
        is_business_account=True,
        profile_pic_url="https://cdn.example.com/standard.jpg",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class HandlerAuditTests(unittest.TestCase):
    def run_handler(self, tmp, profile, config=None):
        buf = io.StringIO()
        old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(file=buf, width=80, no_color=True,
                                 legacy_windows=False)
        else:
            ui.console = ui.Console(file=buf, width=80)
        session = MagicMock()
        session.is_logged_in = False
        session.logged_in_as = None
        if config is None:
            config = Config(report_dir=str(Path(tmp) / "output"),
                            session_dir=str(tmp))
        app = InstaEyeApp(config=config,
                          config_path=Path(tmp) / "config.json",
                          session=session,
                          input_fn=lambda prompt="": "dark.ibrahim")
        meta = {
            "path": str(Path(tmp) / "output" / "dark.ibrahim"
                        / "profile_pic.jpg"),
            "size_kb": 1.0, "size_bytes": 1024, "format": "jpeg",
            "width": 1080, "height": 1080, "sha256": "b" * 64,
            "duplicate": False, "integrity_verified": True,
        }
        try:
            with patch.object(app, "get_profile", return_value=profile), \
                    patch("insta_eye.app.download_image",
                          return_value=meta) as mocked:
                app.download_profile_pic()
            return ANSI_RE.sub("", buf.getvalue()), mocked
        finally:
            ui.console = old_console

    def test_hd_url_preferred_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(
                profile_pic_url_hd="https://cdn.example.com/hd.jpg"
            )
            _out, mocked = self.run_handler(tmp, profile)
            self.assertEqual(
                mocked.call_args.args[0], "https://cdn.example.com/hd.jpg"
            )

    def test_hd_failure_falls_back_to_standard_url(self):
        class Profile:
            username = "dark.ibrahim"
            full_name = "DARK IBRAHIM"
            userid = 1
            biography = ""
            external_url = ""
            followers = 1
            followees = 1
            mediacount = 1
            is_private = False
            is_verified = False
            is_business_account = True
            profile_pic_url = "https://cdn.example.com/standard.jpg"

            @property
            def profile_pic_url_hd(self):
                raise RuntimeError("restricted")

        with tempfile.TemporaryDirectory() as tmp:
            _out, mocked = self.run_handler(tmp, Profile())
            self.assertEqual(
                mocked.call_args.args[0],
                "https://cdn.example.com/standard.jpg",
            )

    def test_output_folder_failure_is_coded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "output"
            blocker.write_text("file, not a folder", encoding="utf-8")
            config = Config(report_dir=str(blocker), session_dir=str(tmp))
            out, mocked = self.run_handler(tmp, fake_profile(), config)
            self.assertIn("[IE-", out)
            mocked.assert_not_called()

    def test_progress_percent_never_exceeds_100(self):
        buf = io.StringIO()
        old_console = ui.console
        try:
            if ui.RICH_AVAILABLE:
                from rich.console import Console

                ui.console = Console(file=buf, width=80, no_color=True,
                                     legacy_windows=False)
            else:
                ui.console = ui.Console(file=buf, width=80)
            ui.progress_line(4500, 1000)
        finally:
            ui.console = old_console
        self.assertIn("100%", ANSI_RE.sub("", buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
